// Compile only with Decision.swift. No Keychain, UI or production keys.
import Foundation
import CryptoKit
import LocalAuthentication
import Security

func rejected(_ action: () throws -> Void) {
    do { try action() } catch { return }
    fatalError("Unexpected acceptance")
}

@main
struct Trials {
    static func main() throws {
        var profile = ["binary": String(repeating: "a", count: 64), "checkout": "/trial",
                       "epoch": String(repeating: "b", count: 64), "exclusive": "verified",
                       "expires": "2000000000", "identifier": "org.example.demo",
                       "info": String(repeating: "c", count: 64), "key": "pending",
                       "provision": String(repeating: "d", count: 64),
                       "resources": String(repeating: "e", count: 64), "team": "TEAMCODE00", "uid": "501"]
        let binding = try enrollmentBinding(profile)
        let registry = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: registry, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: registry) }
        let current = registry.appendingPathComponent(binding)
        try FileManager.default.createDirectory(at: current, withIntermediateDirectories: false)
        try JSONEncoder().encode(profile).write(to: current.appendingPathComponent("v1.json"))
        try checkRegistry(registry.path)
        try Data().write(to: registry.appendingPathComponent(String(repeating: "A", count: 64)))
        rejected { try checkRegistry(registry.path) }
        precondition(binding == "703ce62f1ff577d75f3985eb4143c6efa2e639e9ca2fb09c7d70f8aa5adf208f")
        profile["key"] = String(repeating: "f", count: 64)
        try require(enrollmentBinding(profile) == binding)
        profile["uid"] = "502"
        try require(enrollmentBinding(profile) != binding)
        for interrupted in [true, false] {
            var reserved = false
            var created = 0
            func attempt() throws {
                _ = try enrollOnce(binding: binding, reserve: { _ in
                    try require(!reserved)
                    reserved = true
                }, create: {
                    created += 1
                    if interrupted { throw GateError.blocked }
                    return String(repeating: "f", count: 64)
                })
            }
            if interrupted { rejected { try attempt() } } else { try attempt() }
            rejected { try attempt() }
            precondition(created == 1)
        }
        for status in [errSecNotAvailable, errSecInteractionNotAllowed] {
            do { try checkReadStatus(status); fatalError("Unavailable Keychain accepted") }
            catch GateError.temporarilyUnavailable {}
        }
        try checkReadStatus(errSecSuccess)
        let cancelled = NSError(domain: LAError.errorDomain, code: LAError.systemCancel.rawValue)
        let locked = NSError(domain: LAError.errorDomain, code: LAError.biometryLockout.rawValue)
        precondition(probeFailure(cancelled) == .temporarilyUnavailable)
        precondition(probeFailure(locked) == .trustLost)
        for failure in [probeFailure(locked), signingFailure(locked)] {
            var reserved = false
            func reserve() throws { try require(!reserved); reserved = true }
            rejected {
                try guarded(reserve: reserve, release: { fatalError("Cleared lockout") }) {
                    throw failure
                }
            }
            precondition(reserved)
            for followUp in [GateError.temporarilyUnavailable, nil] {
                rejected {
                    try guarded(reserve: reserve, release: { reserved = false }) {
                        if let followUp { throw followUp }
                    }
                }
                precondition(reserved)
            }
        }
        var busy = false
        rejected {
            try guarded(reserve: { busy = true }, release: { busy = false }) {
                throw GateError.temporarilyUnavailable
            }
        }
        precondition(!busy)
        rejected {
            try guarded(reserve: { busy = true }, release: { throw GateError.blocked }) {}
        }
        precondition(busy)
        let epoch = String(repeating: "e", count: 64)
        let oid = String(repeating: "a", count: 64)
        let key = P256.Signing.PrivateKey()
        let challenge = UUID()
        let checkout = "/example"
        let fields: Fields = [
            "origin": "https://github.com/eriezelagera/reinsly.git", "checkout": checkout,
            "scope": "fixture", "phase": "postflight", "checks": "offline,independent_review",
            "risk": "low", "branch": "feat/example", "base": oid, "request": oid,
            "policy": oid, "main": oid, "author": "author", "reviewer": "reviewer",
            "provenance": "trial", "report": oid, "tests": oid, "tree": oid,
            "preflight": oid, "identities": oid, "title": "feat: test", "message": "feat: test",
            "through": "push", "old": oid, "head": oid, "timestamp": "100"
        ]
        func make(_ input: Fields) throws -> Intent {
            try Intent(input, checkout: checkout, epoch: epoch)
        }
        let intent = try make(fields)
        let signature = try key.signature(for: intent.message(100, challenge))
        let receipt = Decision(issued: 100, challenge: challenge, signature: signature.rawRepresentation)
        try receipt.verify(intent, key.publicKey, now: 101)
        for field in fields.keys {
            var changed = fields
            changed[field]! += "x"
            rejected { try receipt.verify(make(changed), key.publicKey, now: 101) }
        }
        var changed = fields
        changed["message"] = "feat: test\nthrough = push"
        rejected { _ = try make(changed) }
        changed = fields
        changed["tree"] = epoch
        rejected { try receipt.verify(make(changed), key.publicKey, now: 101) }
        rejected { try receipt.verify(intent, P256.Signing.PrivateKey().publicKey, now: 101) }
        rejected { try receipt.verify(intent, key.publicKey, now: 86500) }
        rejected { try receipt.verify(intent, key.publicKey, now: 99) }
        rejected { try receipt.verify(Intent(fields, checkout: checkout, epoch: oid), key.publicKey, now: 101) }
        precondition(!intent.permits("merge") && !intent.permits("publish") && !intent.permits("pr"))
        changed = fields
        changed["through"] = "postflight"
        for name in ["head", "old", "timestamp"] { changed[name] = nil }
        let review = try make(changed)
        precondition(!review.permits("consume-commit") && !review.permits("consume-push"))
        print("Synthetic signature and permission trials passed")
    }
}
