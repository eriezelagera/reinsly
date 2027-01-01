import Darwin
import Foundation
import Security

// Keep the anti-rollback witness in a different trust domain from the state file.
// A missing state and existing witness (including a crash between writes) stops the run.
protocol Witness {
    func read(_ slot: String) throws -> Data?
    func insert(_ slot: String, _ value: Data) throws
}

struct KeychainWitness: Witness {
    private func item(_ slot: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecUseDataProtectionKeychain as String: true,
         kSecAttrService as String: "ReinslyVerifier.v1", kSecAttrAccount as String: slot]
    }

    func read(_ slot: String) throws -> Data? {
        var query = item(slot)
        query[kSecReturnData as String] = true
        var result: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let data = result as? Data else { throw Failure.blocked }
        return data
    }

    func insert(_ slot: String, _ value: Data) throws {
        var query = item(slot)
        query[kSecValueData as String] = value
        query[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        try check(SecItemAdd(query as CFDictionary, nil) == errSecSuccess)
    }
}

struct Phase: Codable {
    let context: Context<Request>
    let job: Challenge
    let proofs: [Proof]
    let receipt: Receipt
}

struct Run: Codable {
    let profile: String
    var sequence = 0
    var lastTime = 0
    var pending: Challenge?
    var pre, post: Phase?
    var tests: Tests?
    var suite: Proof?
    var spent = [String: Challenge]()
    var completed = [String: Proof]()
    var retired = [String]()
}

struct Journal {
    let directory: URL
    let witness: any Witness
    let profile: Profile
    // Must recheck the live protected epoch, host isolation, baseline, gate code,
    // signer identities, revocation and receiver policy. No default success path.
    let authorize: (Profile) throws -> Int

    // One verifier process owns all ports. Queue each short transaction in
    // arrival order. The directory lock still rejects a second service owner.
    private static let transactions = DispatchQueue(label: "ReinslyVerifier.journal")

    func access<T>(write: Bool, _ body: (inout Run, Int) throws -> T) throws -> T {
        let marker = Self.transactions.label
        try check(Thread.current.threadDictionary[marker] == nil)
        return try Self.transactions.sync {
            let local = Thread.current.threadDictionary
            local[marker] = true
            defer { local.removeObject(forKey: marker) }
            return try locked(write: write, body)
        }
    }

    private func locked<T>(write: Bool, _ body: (inout Run, Int) throws -> T) throws -> T {
        try profile.validate()
        let fd = open(directory.path, O_RDONLY | O_NOFOLLOW | O_DIRECTORY | O_CLOEXEC)
        try check(fd >= 0)
        defer { close(fd) }
        var info = stat()
        try check(fstat(fd, &info) == 0 && info.st_uid == geteuid() && info.st_mode & 0o077 == 0)
        try check(flock(fd, LOCK_EX | LOCK_NB) == 0)
        let now = try authorize(profile)
        let key = try Wire.digest(profile)
        let file = directory.appendingPathComponent(profile.epoch + ".json")
        let slot = { (index: Int) in profile.epoch + "." + String(index) }
        var run = Run(profile: key)
        if FileManager.default.fileExists(atPath: file.path) {
            try check(lstat(file.path, &info) == 0 && info.st_uid == geteuid() &&
                      info.st_nlink == 1 && info.st_mode & S_IFMT == S_IFREG && info.st_size <= 4_194_304)
            let data = try Data(contentsOf: file)
            run = try JSONDecoder().decode(Run.self, from: data)
            try check(run.profile == key && run.sequence > 0 && run.sequence < 10000)
            try check(try witness.read(slot(run.sequence)) == Data(sha(data).utf8))
        }
        try check(try witness.read(slot(run.sequence + 1)) == nil)
        try check(now >= run.lastTime && now > 0)
        if let pre = run.pre { try check(now - pre.job.started < 86400) }
        let value = try body(&run, now)
        if write {
            let end = try authorize(profile)
            try check(end >= now && end - now < 60)
            run.lastTime = end
            run.sequence += 1
            let data = try JSONEncoder().encode(run)
            try check(data.count <= 4_194_304)
            try witness.insert(slot(run.sequence), Data(sha(data).utf8))
            try data.write(to: file, options: .atomic)
            try check(fsync(fd) == 0)
        }
        return value
    }
}
