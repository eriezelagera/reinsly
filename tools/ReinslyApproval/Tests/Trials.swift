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
