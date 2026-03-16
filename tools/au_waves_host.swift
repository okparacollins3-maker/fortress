import AVFoundation
import AudioToolbox
import Foundation

enum ToolError: Error, CustomStringConvertible {
    case usage(String)
    case componentNotFound(String)
    case instantiateTimeout(String)
    case instantiateFailed(String)
    case parameterNotFound(String)
    case invalidValue(String)

    var description: String {
        switch self {
        case let .usage(message):
            return message
        case let .componentNotFound(message):
            return message
        case let .instantiateTimeout(message):
            return message
        case let .instantiateFailed(message):
            return message
        case let .parameterNotFound(message):
            return message
        case let .invalidValue(message):
            return message
        }
    }
}

func canonical(_ value: String) -> String {
    let lowered = value.lowercased()
    let allowed = CharacterSet.alphanumerics
    let transformed = lowered.unicodeScalars.map { scalar -> Character in
        if allowed.contains(scalar) {
            return Character(scalar)
        }
        return "_"
    }
    let raw = String(transformed)
    return raw
        .split(separator: "_", omittingEmptySubsequences: true)
        .joined(separator: "_")
}

func jsonPrint(_ payload: Any) {
    guard JSONSerialization.isValidJSONObject(payload),
          let data = try? JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys]),
          let text = String(data: data, encoding: .utf8)
    else {
        print("{\"ok\":false,\"error\":\"json_encode_failed\"}")
        return
    }
    print(text)
}

func collectComponents() -> [AVAudioUnitComponent] {
    let manager = AVAudioUnitComponentManager.shared()
    let types: [OSType] = [
        OSType(kAudioUnitType_Effect),
        OSType(kAudioUnitType_MusicEffect),
        OSType(kAudioUnitType_MusicDevice),
    ]
    var out: [AVAudioUnitComponent] = []
    var seen: Set<String> = []
    for type in types {
        let desc = AudioComponentDescription(
            componentType: type,
            componentSubType: 0,
            componentManufacturer: 0,
            componentFlags: 0,
            componentFlagsMask: 0
        )
        for component in manager.components(matching: desc) {
            let key = "\(component.name)|\(component.audioComponentDescription.componentType)|\(component.audioComponentDescription.componentSubType)|\(component.audioComponentDescription.componentManufacturer)"
            if seen.contains(key) {
                continue
            }
            seen.insert(key)
            out.append(component)
        }
    }
    return out
}

func scoreComponent(_ component: AVAudioUnitComponent, query: String, queryTokens: [String]) -> Int {
    let name = component.name
    let key = canonical(name)
    let keyTokens = key.split(separator: "_").map(String.init)
    var score = 0
    var matched = false
    if key == query {
        score += 10_000
        matched = true
    }
    if key.contains(query) {
        score += 2_000
        matched = true
    }
    if query.contains(key) {
        score += 1_200
        matched = true
    }
    let tokens = Set(keyTokens)
    for token in queryTokens where tokens.contains(token) {
        score += 120
        matched = true
    }
    if !keyTokens.isEmpty {
        let initials = keyTokens.compactMap { $0.first }.map(String.init).joined()
        if !initials.isEmpty {
            let prefixLen = min(3, initials.count)
            let prefix = String(initials.prefix(prefixLen))
            if query.hasPrefix(prefix) {
                score += 350
                matched = true
            }
        }
        if let last = keyTokens.last, last.count >= 3, query.contains(last) {
            score += 700
            matched = true
        }
    }
    if !matched {
        return 0
    }
    if score > 0 && (name.contains("(m)") || name.contains("(s)")) {
        score += 20
    }
    if name.lowercased().contains("waveshell") {
        score -= 5_000
    }
    return score
}

func findComponent(query rawQuery: String, components: [AVAudioUnitComponent]) -> AVAudioUnitComponent? {
    let query = canonical(rawQuery)
    guard !query.isEmpty else {
        return nil
    }
    let queryTokens = query.split(separator: "_").map(String.init)

    func rank(_ source: [AVAudioUnitComponent]) -> AVAudioUnitComponent? {
        let ranked = source
            .map { component in
                (scoreComponent(component, query: query, queryTokens: queryTokens), component)
            }
            .filter { $0.0 > 0 }
            .sorted { lhs, rhs in
                if lhs.0 == rhs.0 {
                    return lhs.1.name < rhs.1.name
                }
                return lhs.0 > rhs.0
            }
        return ranked.first?.1
    }

    let wavesOnly = components.filter { component in
        component.manufacturerName.lowercased().contains("waves")
    }
    return rank(wavesOnly)
}

func instantiateComponent(_ component: AVAudioUnitComponent, timeout: TimeInterval = 20.0) throws -> AVAudioUnit {
    let semaphore = DispatchSemaphore(value: 0)
    var resolvedUnit: AVAudioUnit?
    var resolvedError: Error?
    AVAudioUnit.instantiate(with: component.audioComponentDescription, options: []) { unit, error in
        resolvedUnit = unit
        resolvedError = error
        semaphore.signal()
    }
    let result = semaphore.wait(timeout: .now() + timeout)
    if result == .timedOut {
        throw ToolError.instantiateTimeout("Timed out instantiating \(component.name)")
    }
    if let resolvedError {
        throw ToolError.instantiateFailed("Instantiate failed for \(component.name): \(resolvedError.localizedDescription)")
    }
    guard let resolvedUnit else {
        throw ToolError.instantiateFailed("Instantiate returned nil for \(component.name)")
    }
    return resolvedUnit
}

func scoreParameter(
    _ parameter: AUParameter,
    query: String,
    queryTokens: [String]
) -> Int {
    let idKey = canonical(parameter.identifier)
    let displayKey = canonical(parameter.displayName)
    var score = 0
    if idKey == query || displayKey == query {
        score += 10_000
    }
    if idKey.contains(query) || displayKey.contains(query) {
        score += 2_000
    }
    if query.contains(idKey) || query.contains(displayKey) {
        score += 1_000
    }
    let tokens = Set((idKey + "_" + displayKey).split(separator: "_").map(String.init))
    for token in queryTokens where tokens.contains(token) {
        score += 80
    }
    return score
}

func findParameter(_ queryRaw: String, in parameters: [AUParameter]) -> AUParameter? {
    let query = canonical(queryRaw)
    guard !query.isEmpty else {
        return nil
    }

    if let address = UInt64(queryRaw) {
        if let exactAddress = parameters.first(where: { UInt64($0.address) == address }) {
            return exactAddress
        }
    }

    let queryTokens = query.split(separator: "_").map(String.init)
    let ranked = parameters
        .map { param in
            (scoreParameter(param, query: query, queryTokens: queryTokens), param)
        }
        .filter { $0.0 > 0 }
        .sorted { lhs, rhs in
            if lhs.0 == rhs.0 {
                return lhs.1.address < rhs.1.address
            }
            return lhs.0 > rhs.0
        }
    return ranked.first?.1
}

func parseFlag(_ args: [String], _ flag: String) -> String? {
    guard let idx = args.firstIndex(of: flag), idx + 1 < args.count else {
        return nil
    }
    return args[idx + 1]
}

func parseIntFlag(_ args: [String], _ flag: String, defaultValue: Int) -> Int {
    guard let raw = parseFlag(args, flag), let value = Int(raw) else {
        return defaultValue
    }
    return value
}

func usage() -> Never {
    jsonPrint([
        "ok": false,
        "error": "usage",
        "hint": "au_waves_host <scan|set|probe|list> --plugin <name> [--parameter <name>] [--value <float>] [--limit <n>]",
    ])
    exit(2)
}

func runList(args: [String], components: [AVAudioUnitComponent]) {
    let contains = parseFlag(args, "--contains").map(canonical)
    let limit = parseIntFlag(args, "--limit", defaultValue: 200)
    let filtered = components
        .filter { component in
            guard let contains else {
                return true
            }
            return canonical(component.name).contains(contains)
        }
        .prefix(max(1, limit))

    let payload = filtered.map { component in
        [
            "name": component.name,
            "type": component.typeName,
            "manufacturer": component.manufacturerName,
        ]
    }
    jsonPrint([
        "ok": true,
        "count": payload.count,
        "components": payload,
    ])
}

func runScan(args: [String], components: [AVAudioUnitComponent]) throws {
    guard let pluginQuery = parseFlag(args, "--plugin") else {
        throw ToolError.usage("Missing --plugin")
    }
    let limit = parseIntFlag(args, "--limit", defaultValue: 10_000)

    guard let component = findComponent(query: pluginQuery, components: components) else {
        throw ToolError.componentNotFound("Component not found for query: \(pluginQuery)")
    }
    let unit = try instantiateComponent(component)
    guard let tree = unit.auAudioUnit.parameterTree else {
        throw ToolError.parameterNotFound("No parameter tree for \(component.name)")
    }
    let params = tree.allParameters.prefix(max(1, limit)).map { param in
        [
            "identifier": param.identifier,
            "display_name": param.displayName,
            "address": Int(param.address),
            "min": Double(param.minValue),
            "max": Double(param.maxValue),
            "value": Double(param.value),
        ] as [String: Any]
    }
    jsonPrint([
        "ok": true,
        "component": component.name,
        "count": params.count,
        "parameters": params,
    ])
}

func runSet(args: [String], components: [AVAudioUnitComponent]) throws {
    guard let pluginQuery = parseFlag(args, "--plugin") else {
        throw ToolError.usage("Missing --plugin")
    }
    guard let parameterQuery = parseFlag(args, "--parameter") else {
        throw ToolError.usage("Missing --parameter")
    }
    guard let valueRaw = parseFlag(args, "--value"), let value = Double(valueRaw) else {
        throw ToolError.invalidValue("Missing/invalid --value")
    }

    guard let component = findComponent(query: pluginQuery, components: components) else {
        throw ToolError.componentNotFound("Component not found for query: \(pluginQuery)")
    }
    let unit = try instantiateComponent(component)
    guard let tree = unit.auAudioUnit.parameterTree else {
        throw ToolError.parameterNotFound("No parameter tree for \(component.name)")
    }
    let all = tree.allParameters
    guard let parameter = findParameter(parameterQuery, in: all) else {
        let sample = all.prefix(20).map { "\($0.identifier):\($0.displayName)" }
        throw ToolError.parameterNotFound(
            "Parameter not found for query '\(parameterQuery)' in \(component.name). Sample: \(sample.joined(separator: ", "))"
        )
    }

    let clamped = min(Double(parameter.maxValue), max(Double(parameter.minValue), value))
    let before = Double(parameter.value)
    parameter.value = AUValue(clamped)
    let after = Double(parameter.value)
    let changed = abs(after - before) > 0.0001

    jsonPrint([
        "ok": true,
        "component": component.name,
        "parameter_identifier": parameter.identifier,
        "parameter_display_name": parameter.displayName,
        "parameter_address": Int(parameter.address),
        "before": before,
        "after": after,
        "requested": value,
        "applied": clamped,
        "min": Double(parameter.minValue),
        "max": Double(parameter.maxValue),
        "changed": changed,
    ])
}

func runProbe(args: [String], components: [AVAudioUnitComponent]) throws {
    guard let pluginQuery = parseFlag(args, "--plugin") else {
        throw ToolError.usage("Missing --plugin")
    }
    let rawValue = parseFlag(args, "--value").flatMap(Double.init) ?? 50.0

    guard let component = findComponent(query: pluginQuery, components: components) else {
        throw ToolError.componentNotFound("Component not found for query: \(pluginQuery)")
    }
    let unit = try instantiateComponent(component)
    guard let tree = unit.auAudioUnit.parameterTree else {
        throw ToolError.parameterNotFound("No parameter tree for \(component.name)")
    }

    let candidates = tree.allParameters.filter { $0.maxValue > $0.minValue }
    guard let parameter = candidates.first else {
        throw ToolError.parameterNotFound("No writable parameters in \(component.name)")
    }

    let minV = Double(parameter.minValue)
    let maxV = Double(parameter.maxValue)
    var applied = rawValue
    if (0.0...100.0).contains(rawValue), maxV > minV {
        applied = minV + ((rawValue / 100.0) * (maxV - minV))
    } else {
        applied = min(maxV, max(minV, rawValue))
    }

    let before = Double(parameter.value)
    parameter.value = AUValue(applied)
    let after = Double(parameter.value)
    let changed = abs(after - before) > 0.0001

    jsonPrint([
        "ok": true,
        "component": component.name,
        "parameter_identifier": parameter.identifier,
        "parameter_display_name": parameter.displayName,
        "parameter_address": Int(parameter.address),
        "before": before,
        "after": after,
        "requested": rawValue,
        "applied": applied,
        "min": minV,
        "max": maxV,
        "changed": changed,
    ])
}

let args = Array(CommandLine.arguments.dropFirst())
guard let command = args.first else {
    usage()
}

let components = collectComponents()

do {
    switch command {
    case "list":
        runList(args: args, components: components)
    case "scan":
        try runScan(args: args, components: components)
    case "set":
        try runSet(args: args, components: components)
    case "probe":
        try runProbe(args: args, components: components)
    default:
        usage()
    }
} catch let error as ToolError {
    jsonPrint([
        "ok": false,
        "error": error.description,
    ])
    exit(1)
} catch {
    jsonPrint([
        "ok": false,
        "error": error.localizedDescription,
    ])
    exit(1)
}
