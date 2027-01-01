import Foundation
import CryptoKit

enum Failure: Error { case blocked, invalid(String, Int) }

func check(_ value: Bool, file: String = #fileID, line: Int = #line) throws {
    guard value else { throw Failure.invalid(file, line) }
}

func sha(_ bytes: Data) -> String {
    SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
}

func matches(_ text: String, _ pattern: String) -> Bool {
    text.range(of: "\\A(?:" + pattern + ")\\z", options: .regularExpression) != nil
}

func oid(_ text: String) -> Bool { matches(text, "[0-9a-f]{64}") }

// Match json.dumps(value, sort_keys=True), including separators and UTF-16 escapes.
// Protocol keys are ASCII. Round-trip comparison rejects extra/duplicate fields,
// alternative encodings, coerced numbers and JSON null in place of absent keys.
enum Wire {
    private static func quote(_ text: String) -> String {
        var result = "\""
        for unit in text.utf16 {
            switch unit {
            case 34: result += "\\\""
            case 92: result += "\\\\"
            case 8: result += "\\b"
            case 9: result += "\\t"
            case 10: result += "\\n"
            case 12: result += "\\f"
            case 13: result += "\\r"
            case 32...126: result.unicodeScalars.append(UnicodeScalar(unit)!)
            default: result += String(format: "\\u%04x", unit)
            }
        }
        return result + "\""
    }

    private static func json(_ object: Any) throws -> String {
        if let text = object as? String { return quote(text) }
        if let value = object as? NSNumber {
            if CFGetTypeID(value) == CFBooleanGetTypeID() { return value.boolValue ? "true" : "false" }
            try check(matches(value.stringValue, "-?[0-9]+"))
            return value.stringValue
        }
        if let values = object as? [Any] {
            return "[" + (try values.map(json)).joined(separator: ", ") + "]"
        }
        guard let map = object as? [String: Any] else { throw Failure.blocked }
        let pairs = try map.keys.sorted().map { key in
            try check(matches(key, "[a-zA-Z0-9_-]+"))
            return try quote(key) + ": " + json(map[key]!)
        }
        return "{" + pairs.joined(separator: ", ") + "}"
    }

    static func encode<T: Encodable>(_ value: T) throws -> Data {
        let raw = try JSONEncoder().encode(value)
        return Data(try json(JSONSerialization.jsonObject(with: raw, options: .fragmentsAllowed)).utf8)
    }

    static func read<T: Codable>(_ type: T.Type, _ bytes: Data) throws -> T {
        try check(!bytes.isEmpty && bytes.count <= 65536)
        let value = try JSONDecoder().decode(type, from: bytes)
        try check(try encode(value) == bytes)
        return value
    }

    static func digest<T: Encodable>(_ value: T) throws -> String {
        sha(try encode([value]))
    }
}

let origin = "https://github.com/eriezelagera/reinsly.git"
let zero = String(repeating: "0", count: 64)

struct Context<T: Codable>: Codable {
    var version = 1
    var project = "reinsly"
    let checkout: String
    var origin: String
    var request: T
}

struct Plan: Codable {
    var through: String
    var head, timestamp, old: String?

    func actions() throws -> [String] {
        switch through {
        case "postflight":
            try check(head == nil && timestamp == nil && old == nil)
            return []
        case "commit":
            try check(old == nil)
            return ["commit"]
        case "push": return ["commit", "push"]
        default: throw Failure.blocked
        }
    }
}

struct Request: Codable {
    var branch, main, policy, base, phase, scope, risk: String
    var checks: [String]
    var tree, preflight, tests, message, title: String?
    var identities: [[String]]?
    var delivery: Plan?

    func snapshot() throws -> Snapshot {
        guard let tree, let preflight else { throw Failure.blocked }
        return Snapshot(branch: branch, main: main, policy: policy, base: base, tree: tree,
                        scope: scope, risk: risk, preflight: preflight)
    }
}

struct Snapshot: Codable, Equatable {
    var branch, main, policy, base, tree, scope, risk, preflight: String
}

struct Tests: Codable {
    let issued: Int
    let snapshot: Snapshot
}

struct Review: Codable {
    let author, reviewer, provenance: String
    let eligible, isolated, fresh: Bool
    let outstanding: Int
}

struct Receipt: Codable {
    let binding: String
    let issued: Int
    let trial: String
    let passed: [String]
    let evidence, authority: [String: String]
    let review: Review?
}

struct Verification: Codable {
    var operation = "verify"
    let receipt: Receipt
}

struct TestResult: Codable {
    var operation = "tests"
    let issued: Int
    let snapshot: Snapshot
}

struct Status: Codable {
    var operation = "status"
    let binding, committed: String
    let pushed: String?
}
