import AppKit
import CryptoKit
import LocalAuthentication
import Security

private let directory = "/Library/ReinslyApproval"
private typealias SigningKey = SecureEnclave.P256.Signing.PrivateKey

// Data protection Keychain, unique signing identity and no shared access groups.
// Insert-only slots make races and uncertain completion fail closed.
struct Vault {
    let epoch: String

    func query(_ name: String) -> [CFString: Any] {
        [kSecClass: kSecClassGenericPassword, kSecUseDataProtectionKeychain: true,
         kSecAttrService: "ReinslyApproval.v1." + epoch, kSecAttrAccount: name,
         kSecAttrSynchronizable: false]
    }

    func get(_ name: String) throws -> Data? {
        var q = query(name)
        q[kSecReturnData] = true
        var item: CFTypeRef?
        let status = SecItemCopyMatching(q as CFDictionary, &item)
        if status == errSecItemNotFound { return nil }
        try checkReadStatus(status)
        guard let data = item as? Data else { throw GateError.blocked }
        return data
    }

    func insert(_ name: String, _ value: Data = Data([1])) throws {
        var q = query(name)
        q[kSecAttrAccessible] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        q[kSecValueData] = value
        try require(SecItemAdd(q as CFDictionary, nil) == errSecSuccess)
    }

    func finishProbe() throws {
        try require(SecItemDelete(query("epoch-in-use") as CFDictionary) == errSecSuccess)
    }
}

@MainActor
private func ask(_ title: String, _ detail: String, _ button: String) throws {
    let app = NSApplication.shared
    app.setActivationPolicy(.accessory)
    let alert = NSAlert()
    alert.messageText = title
    alert.informativeText = "Check the original evidence independently, including reviewer identity, isolation and freshness. Confirm all checks passed with no outstanding findings. No PR, merge or publication."
    let scroll = NSScrollView(frame: NSRect(x: 0, y: 0, width: 590, height: 310))
    scroll.hasVerticalScroller = true
    let text = NSTextView(frame: NSRect(origin: .zero, size: scroll.contentSize))
    text.isEditable = false
    text.isVerticallyResizable = true
    text.autoresizingMask = [.width]
    text.font = .monospacedSystemFont(ofSize: 12, weight: .regular)
    text.string = detail
    scroll.documentView = text
    alert.accessoryView = scroll
    alert.addButton(withTitle: "Cancel").keyEquivalent = "\r"
    alert.addButton(withTitle: button).keyEquivalent = ""
    app.activate()
    try require(alert.runModal() == .alertSecondButtonReturn)
}

private func biometrics(_ context: LAContext) throws -> Data {
    context.touchIDAuthenticationAllowableReuseDuration = 0
    context.localizedFallbackTitle = ""
    var error: NSError?
    guard context.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: &error)
    else { throw probeFailure(error) }
    guard context.biometryType == .touchID, let state = context.domainState.biometry.stateHash
    else { throw GateError.blocked }
    return state
}

private func validateBuild(_ config: Fields) throws {
    var code: SecCode?
    var disk: SecStaticCode?
    var details: CFDictionary?
    guard SecCodeCopySelf([], &code) == errSecSuccess, let code,
          SecCodeCheckValidity(code, [], nil) == errSecSuccess,
          SecCodeCopyStaticCode(code, [], &disk) == errSecSuccess, let disk,
          SecCodeCopySigningInformation(disk, SecCSFlags(rawValue: kSecCSSigningInformation), &details) == errSecSuccess,
          let info = details as? [CFString: Any],
          let flags = info[kSecCodeInfoFlags] as? UInt32,
          let team = info[kSecCodeInfoTeamIdentifier] as? String,
          let identifier = info[kSecCodeInfoIdentifier] as? String,
          let entitlements = info[kSecCodeInfoEntitlementsDict] as? [String: Any]
    else { throw GateError.blocked }
    let runtime: UInt32 = 0x10000  // kSecCodeSignatureRuntime in CSCommon.h
    try require(flags & runtime != 0 && team == config["team"] &&
                identifier == config["identifier"] &&
                entitlements["com.apple.application-identifier"] as? String == team + "." + identifier)
    let allowed: Set<String> = ["com.apple.application-identifier", "com.apple.developer.team-identifier"]
    try require(Set(entitlements.keys).isSubset(of: allowed))
}

private func profile(_ checkout: String) throws -> Fields {
    let binary = directory + "/ReinslyApproval"
    let file = directory + "/" + hash(Data(checkout.utf8))
    try require(Bundle.main.executableURL?.resolvingSymlinksInPath().path == binary)
    for path in ["/Library", directory, binary, file] {
        let attributes = try FileManager.default.attributesOfItem(atPath: path)
        let expected: FileAttributeType = path == file || path == binary ? .typeRegular : .typeDirectory
        try require(attributes[.type] as? FileAttributeType == expected &&
                    attributes[.ownerAccountID] as? Int == 0 &&
                    (attributes[.posixPermissions] as? Int ?? 511) & 0o022 == 0 &&
                    access(path, W_OK) != 0)
    }
    let data = try Data(contentsOf: URL(fileURLWithPath: file))
    let config = try JSONDecoder().decode(Fields.self, from: data)
    try validateBuild(config)
    let executable = try Data(contentsOf: URL(fileURLWithPath: binary))
    try require(config["checkout"] == checkout && config["uid"] == String(getuid()) &&
                config["binary"] == hash(executable) && hexID(config["epoch"]) &&
                config["exclusive"] == "verified")
    return config
}

@main
struct Companion {
    @MainActor static func main() {
        do { try run() } catch {
            FileHandle.standardError.write(Data("Approval unavailable or declined. Reconcile with operator.\n".utf8))
            exit(1)
        }
    }

    @MainActor private static func run() throws {
        try require(CommandLine.arguments.count == 2)
        let operation = CommandLine.arguments[1]
        let data = FileHandle.standardInput.readDataToEndOfFile()
        try require(data.count < 32768)
        let fields = try JSONDecoder().decode(Fields.self, from: data)
        guard let checkout = fields["checkout"] else { throw GateError.blocked }
        let config = try profile(checkout)
        let vault = Vault(epoch: config["epoch"]!)
        let context = LAContext()
        defer { context.invalidate() }
        if operation == "enroll" {
            try require(config["key"] == "pending" && SecureEnclave.isAvailable)
            let domain = try biometrics(context)
            try ask("Enroll an exclusive Touch ID account?", checkout + "\n" + vault.epoch +
                    "\nOnly proceed if every enrolled finger is yours.", "Enroll")
            guard let acl = SecAccessControlCreateWithFlags(nil, kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
                                                             [.privateKeyUsage, .biometryCurrentSet], nil)
            else { throw GateError.blocked }
            let key = try SigningKey(accessControl: acl, authenticationContext: context)
            context.localizedReason = "Enroll Reinsly approval key for this device"
            _ = try key.signature(for: Data(vault.epoch.utf8))
            try vault.insert("domain", domain)
            try vault.insert("key", key.dataRepresentation)
            print(hash(key.publicKey.rawRepresentation))
            return
        }
        try require(hexID(config["key"]))
        let intent = try Intent(fields, checkout: checkout, epoch: vault.epoch)
        try require(intent.permits(operation))
        let answer = try guarded(reserve: { try vault.insert("epoch-in-use") },
                                 release: { try vault.finishProbe() }) {
            try respond(operation, intent, vault, config, context)
        }
        print(answer)
    }

    @MainActor private static func respond(_ operation: String, _ intent: Intent, _ vault: Vault,
                                           _ config: Fields, _ context: LAContext) throws -> String {
        let fields = intent.fields
        let key = try checkedKey(context, vault, config)
        let record = intent.slot + ".receipt"
        if try vault.get(record) == nil {
            try require(operation == "confirm")
            let challenge = UUID()
            try vault.insert(intent.slot + ".pending", Data(challenge.uuidString.utf8))
            let action: String
            switch fields["through"] {
            case "push": action = "Approve review, commit and push"
            case "commit": action = "Approve review and commit"
            case "postflight": action = "Approve review only"
            default: action = "Approve preflight only"
            }
            try ask(action + "?", intent.display, action)
            context.localizedReason = action + " for " + fields["scope"]! + " " + String(fields["request"]!.prefix(12))
            let issued = Int(Date().timeIntervalSince1970)
            let signature: P256.Signing.ECDSASignature
            do {
                signature = try key.signature(for: intent.message(issued, challenge))
            } catch {
                throw signingFailure(error as NSError)
            }
            let decision = Decision(issued: issued, challenge: challenge, signature: signature.rawRepresentation)
            _ = try checkedKey(LAContext(), vault, config)
            try vault.insert(record, JSONEncoder().encode(decision))
        }
        guard let raw = try vault.get(record) else { throw GateError.blocked }
        let decision = try JSONDecoder().decode(Decision.self, from: raw)
        let pending = try vault.get(intent.slot + ".pending")
        try require(pending == Data(decision.challenge.uuidString.utf8))
        try decision.verify(intent, key.publicKey, now: Int(Date().timeIntervalSince1970))
        if operation == "consume-push" {
            let commit = try vault.get(intent.slot + ".consume-commit")
            try require(commit == decision.signature)
        }
        if operation.hasPrefix("consume-") {
            try vault.insert(intent.slot + "." + operation, decision.signature)
        }
        return "\(decision.issued) \(hash(decision.signature))"
    }

    private static func checkedKey(_ context: LAContext, _ vault: Vault, _ config: Fields) throws -> SigningKey {
        do {
            let state = try biometrics(context)
            guard try vault.get("revoked") == nil, try vault.get("domain") == state,
                  let wrapped = try vault.get("key") else { throw GateError.blocked }
            let key = try SigningKey(dataRepresentation: wrapped, authenticationContext: context)
            try require(hash(key.publicKey.rawRepresentation) == config["key"])
            return key
        } catch GateError.temporarilyUnavailable {
            throw GateError.temporarilyUnavailable
        } catch {
            throw GateError.trustLost
        }
    }
}
