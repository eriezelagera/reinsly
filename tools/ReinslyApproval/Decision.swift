import Foundation
import CryptoKit
import LocalAuthentication
import Security

enum GateError: Error { case blocked, temporarilyUnavailable, trustLost }

// Reserve durably before any trust probe. Never depend on another write
// succeeding after lockout. Only the successful inserter can reach release.
func guarded<T>(reserve: () throws -> Void, release: () throws -> Void,
                operation: () throws -> T) throws -> T {
    try reserve()
    let result: T
    do {
        result = try operation()
    } catch GateError.trustLost {
        throw GateError.trustLost
    } catch {
        try release()
        throw error
    }
    try release()
    return result
}

func signingFailure(_ error: NSError) -> GateError {
    // Only an unambiguous cancellation can end signing without recovery.
    guard error.userInfo[NSUnderlyingErrorKey] == nil else { return .trustLost }
    if error.domain == NSOSStatusErrorDomain && error.code == Int(errSecUserCanceled) {
        return .blocked
    }
    if error.domain == LAError.errorDomain && error.code == LAError.userCancel.rawValue {
        return .blocked
    }
    return .trustLost
}

// An interrupted probe is not a trust decision. A confirmed lockout, changed
// biometric set or unverifiable enrollment requires recovery under policy.
func probeFailure(_ error: NSError?) -> GateError {
    guard let error, error.domain == LAError.errorDomain,
          error.userInfo[NSUnderlyingErrorKey] == nil else { return .trustLost }
    switch LAError.Code(rawValue: error.code) {
    case .systemCancel, .appCancel, .notInteractive: return .temporarilyUnavailable
    default: return .trustLost
    }
}

func checkReadStatus(_ status: OSStatus) throws {
    if status == errSecInteractionNotAllowed || status == errSecNotAvailable {
        throw GateError.temporarilyUnavailable
    }
    try require(status == errSecSuccess)
}

func require(_ ok: Bool) throws {
    guard ok else { throw GateError.blocked }
}

func hash(_ data: Data) -> String {
    SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
}

func hexID(_ value: String?) -> Bool {
    guard let value else { return false }
    return value.utf8.count == 64 && value.utf8.allSatisfy {
        (48...57).contains($0) || (97...102).contains($0)
    }
}

typealias Fields = [String: String]

// Check only entry types. Other users' records remain private.
func checkRegistry(_ directory: String) throws {
    let manager = FileManager.default
    for name in try manager.contentsOfDirectory(atPath: directory) where hexID(name.lowercased()) {
        let attributes = try manager.attributesOfItem(atPath: directory + "/" + name)
        try require(attributes[.type] as? FileAttributeType == .typeDirectory)
    }
}

// Only the public fingerprint changes between the two administrator records.
func enrollmentBinding(_ config: Fields) throws -> String {
    let keys = ["binary", "checkout", "epoch", "exclusive", "expires", "identifier",
                "info", "provision", "resources", "team", "uid"]
    try require(Set(config.keys) == Set(keys + ["key"]))
    try require(config.values.allSatisfy {
        (1...512).contains($0.utf8.count) && $0.utf8.allSatisfy { (32...126).contains($0) }
    })
    let fields = keys.map { "\($0)=\(config[$0]!)" }.joined(separator: "\n")
    return hash(Data(("Reinsly enrollment v1\n" + fields).utf8))
}

// Reserve once per epoch, before creating any key. Never clear on interruption.
func enrollOnce(binding: String, reserve: (Data) throws -> Void,
                create: () throws -> String) throws -> String {
    try reserve(Data(binding.utf8))
    let fingerprint = try create()
    try require(hexID(fingerprint))
    return fingerprint
}

// Only the parsed fields rendered in the native view enter the signed message.
// Sorted printable, single-line keys and values give one unambiguous representation.
struct Intent {
    let fields: Fields
    let phase: String
    let slot: String
    let display: String

    init(_ input: Fields, checkout: String, epoch: String) throws {
        guard let phase = input["phase"], let scope = input["scope"],
              let branch = input["branch"], let checks = input["checks"] else {
            throw GateError.blocked
        }
        try require(input["checkout"] == checkout && hexID(epoch))
        try require(input["origin"] == "https://github.com/eriezelagera/reinsly.git")
        try require(["low", "medium", "high", "very_high"].contains(input["risk"]))
        try require(scope.range(of: "^[a-z][a-z0-9_-]{0,63}$", options: .regularExpression) != nil)
        try require(branch.range(of: "^(feat|fix|hotfix|chore|release)/[a-z0-9-]+$", options: .regularExpression) != nil)
        var keys: Set<String> = ["checkout", "origin", "branch", "scope", "risk", "phase", "checks"]
        var hashes = ["base", "main", "policy", "request"]
        let names = Set(checks.split(separator: ",").map(String.init))
        if phase == "postflight" {
            try require(names.isSuperset(of: ["offline", "independent_review"]))
            keys.formUnion(["message", "title", "through"])
            hashes += ["tree", "identities", "tests", "preflight"]
            guard let action = input["through"], ["postflight", "commit", "push"].contains(action)
            else { throw GateError.blocked }
            if action != "postflight" {
                hashes.append("head")
                keys.insert("timestamp")
                try require(Int(input["timestamp"] ?? "") != nil)
            }
            if action == "push" {
                hashes.append("old")
                try require(input["old"] == input["base"] || input["old"] == String(repeating: "0", count: 64))
            }
        } else {
            try require(phase == "preflight" && names.contains("scope"))
            if input["risk"] == "very_high" {
                try require(names.isSuperset(of: ["impact", "design", "direction", "independent_review"]))
            }
        }
        if names.contains("independent_review") {
            keys.formUnion(["author", "reviewer", "provenance"])
            hashes.append("report")
            try require(input["author"] != input["reviewer"])
        }
        try require(Set(input.keys) == keys.union(hashes) && hashes.allSatisfy { hexID(input[$0]) })
        try require(input.values.allSatisfy {
            (1...512).contains($0.utf8.count) && $0.utf8.allSatisfy { (32...126).contains($0) }
        })
        fields = input
        self.phase = phase
        slot = hash(Data("reinsly/v1/\(epoch)/\(scope)/\(phase)".utf8))
        display = input.keys.sorted().map { "\($0) = \(input[$0]!)" }.joined(separator: "\n")
    }

    func message(_ issued: Int, _ challenge: UUID) -> Data {
        Data("Reinsly approval v1\n\(slot)\n\(issued)\n\(challenge.uuidString)\n\(display)".utf8)
    }

    func permits(_ operation: String) -> Bool {
        switch operation {
        case "verify", "confirm": return true
        case "consume-commit": return ["commit", "push"].contains(fields["through"])
        case "consume-push": return fields["through"] == "push"
        default: return false
        }
    }
}

struct Decision: Codable {
    let issued: Int
    let challenge: UUID
    let signature: Data

    func verify(_ intent: Intent, _ key: P256.Signing.PublicKey, now: Int) throws {
        try require(issued > 0 && issued <= now && now - issued < 86400)
        let sig = try P256.Signing.ECDSASignature(rawRepresentation: signature)
        try require(key.isValidSignature(sig, for: intent.message(issued, challenge)))
    }
}
