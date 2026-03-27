import AVFoundation
import AudioToolbox
import Foundation

// ── AUSoundFieldPanner component codes ─────────────────────────────────────
// Confirmed via: auval -a | grep -i panner
// aupn ambi appl — Apple: AUSoundFieldPanner
// kAudioUnitType_Panner = 'aupn' = 0x6175706E
let kAtmosPannerType: OSType = 0x6175_706E  // 'aupn'
let kAtmosPannerSubType: OSType = 0x616D_6269  // 'ambi'
let kAtmosPannerMfr: OSType = 0x6170_706C  // 'appl'

enum ToolError: Error, CustomStringConvertible {
    case usage(String)
    case componentNotFound(String)
    case instantiateTimeout(String)
    case instantiateFailed(String)
    case parameterNotFound(String)
    case invalidValue(String)

    var description: String {
        switch self {
        case let .usage(m): return m
        case let .componentNotFound(m): return m
        case let .instantiateTimeout(m): return m
        case let .instantiateFailed(m): return m
        case let .parameterNotFound(m): return m
        case let .invalidValue(m): return m
        }
    }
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

func parseFlag(_ args: [String], _ flag: String) -> String? {
    guard let idx = args.firstIndex(of: flag), idx + 1 < args.count else { return nil }
    return args[idx + 1]
}

func parseIntFlag(_ args: [String], _ flag: String, defaultValue: Int) -> Int {
    guard let raw = parseFlag(args, flag), let v = Int(raw) else { return defaultValue }
    return v
}

// ── Find AUSoundFieldPanner via AVAudioUnitComponentManager ─────────────────
func findPannerComponent() -> AVAudioUnitComponent? {
    let manager = AVAudioUnitComponentManager.shared()
    let desc = AudioComponentDescription(
        componentType: kAtmosPannerType,
        componentSubType: 0,
        componentManufacturer: 0,
        componentFlags: 0,
        componentFlagsMask: 0
    )
    let all = manager.components(matching: desc)
    // Prefer exact match (ambi/appl), otherwise return first panner
    for comp in all {
        let cd = comp.audioComponentDescription
        if cd.componentSubType == kAtmosPannerSubType &&
           cd.componentManufacturer == kAtmosPannerMfr {
            return comp
        }
    }
    return all.first
}

// ── Also find via AudioComponentFindNext (lower-level fallback) ─────────────
func findPannerComponentLowLevel() -> AudioComponent? {
    var desc = AudioComponentDescription(
        componentType: kAtmosPannerType,
        componentSubType: kAtmosPannerSubType,
        componentManufacturer: kAtmosPannerMfr,
        componentFlags: 0,
        componentFlagsMask: 0
    )
    return AudioComponentFindNext(nil, &desc)
}

// ── Instantiate via AVAudioUnit ─────────────────────────────────────────────
func instantiateAVComponent(_ comp: AVAudioUnitComponent, timeout: TimeInterval = 20.0) throws -> AVAudioUnit {
    let sem = DispatchSemaphore(value: 0)
    var unit: AVAudioUnit?
    var err: Error?
    AVAudioUnit.instantiate(with: comp.audioComponentDescription, options: []) { u, e in
        unit = u; err = e; sem.signal()
    }
    if sem.wait(timeout: .now() + timeout) == .timedOut {
        throw ToolError.instantiateTimeout("Timed out instantiating \(comp.name)")
    }
    if let e = err { throw ToolError.instantiateFailed("Instantiate error: \(e.localizedDescription)") }
    guard let u = unit else { throw ToolError.instantiateFailed("Instantiate returned nil") }
    return u
}

// ── Collect all params from AUAudioUnit parameter tree ──────────────────────
func collectParams(from unit: AVAudioUnit) -> [AUParameter] {
    guard let tree = unit.auAudioUnit.parameterTree else { return [] }
    return tree.allParameters
}

// ── Low-level param get/set via AudioUnit API (works without audio engine) ──
func getParamLowLevel(au: AudioUnit, paramID: AudioUnitParameterID, scope: AudioUnitScope = kAudioUnitScope_Global) -> Float32? {
    var value: AudioUnitParameterValue = 0
    let status = AudioUnitGetParameter(au, paramID, scope, 0, &value)
    guard status == noErr else { return nil }
    return value
}

func setParamLowLevel(au: AudioUnit, paramID: AudioUnitParameterID, value: Float32, scope: AudioUnitScope = kAudioUnitScope_Global) -> OSStatus {
    return AudioUnitSetParameter(au, paramID, scope, 0, value, 0)
}

// ── Commands ────────────────────────────────────────────────────────────────

func runInfo() {
    var componentCount = 0
    var compDesc = AudioComponentDescription(
        componentType: kAtmosPannerType,
        componentSubType: 0,
        componentManufacturer: 0,
        componentFlags: 0,
        componentFlagsMask: 0
    )

    var components: [[String: Any]] = []
    var comp = AudioComponentFindNext(nil, &compDesc)
    while let c = comp {
        componentCount += 1
        var nameRef: Unmanaged<CFString>?
        var name = "(unknown)"
        if AudioComponentCopyName(c, &nameRef) == noErr, let ref = nameRef {
            name = ref.takeRetainedValue() as String
        }
        var cd = AudioComponentDescription()
        AudioComponentGetDescription(c, &cd)
        components.append([
            "name": name,
            "type": String(format: "%08X", cd.componentType),
            "subtype": String(format: "%08X", cd.componentSubType),
            "manufacturer": String(format: "%08X", cd.componentManufacturer),
        ])
        comp = AudioComponentFindNext(c, &compDesc)
    }

    jsonPrint([
        "ok": true,
        "panner_type_fourcc": "aupn",
        "target_subtype": "ambi",
        "target_manufacturer": "appl",
        "components_found": componentCount,
        "components": components,
    ])
}

func runScan(args: [String]) throws {
    guard let comp = findPannerComponent() else {
        // Try low-level
        guard let llComp = findPannerComponentLowLevel() else {
            throw ToolError.componentNotFound(
                "AUSoundFieldPanner (aupn/ambi/appl) not found. " +
                "Ensure Logic Pro is installed (provides the AU)."
            )
        }
        // Instantiate low-level
        var au: AudioUnit?
        var desc = AudioComponentDescription(
            componentType: kAtmosPannerType,
            componentSubType: kAtmosPannerSubType,
            componentManufacturer: kAtmosPannerMfr,
            componentFlags: 0,
            componentFlagsMask: 0
        )
        let status = AudioComponentInstanceNew(llComp, &au)
        guard status == noErr, let audioUnit = au else {
            throw ToolError.instantiateFailed("AudioComponentInstanceNew failed: \(status)")
        }
        AudioUnitInitialize(audioUnit)

        // Probe low-level params 0..31
        var found: [[String: Any]] = []
        for paramID in AudioUnitParameterID(0)..<AudioUnitParameterID(32) {
            if let val = getParamLowLevel(au: audioUnit, paramID: paramID) {
                // Try to get param info
                var info = AudioUnitParameterInfo()
                var infoSize = UInt32(MemoryLayout<AudioUnitParameterInfo>.size)
                let infoStatus = AudioUnitGetProperty(
                    audioUnit,
                    kAudioUnitProperty_ParameterInfo,
                    kAudioUnitScope_Global,
                    paramID,
                    &info,
                    &infoSize
                )
                var name = "param_\(paramID)"
                var minV: Float = 0, maxV: Float = 1, defV: Float = 0
                if infoStatus == noErr {
                    minV = info.minValue; maxV = info.maxValue; defV = info.defaultValue
                    // kAudioUnitParameterFlag_HasCFNameString = 1 << 29 = 0x20000000
                    let rawFlags = info.flags.rawValue
                    if rawFlags & UInt32(1 << 29) != 0 {
                        if let cfName = info.cfNameString {
                            name = cfName.takeUnretainedValue() as String
                        }
                    } else {
                        name = withUnsafeBytes(of: info.name) { bytes in
                            String(bytes: bytes.prefix(while: { $0 != 0 }), encoding: .utf8) ?? "param_\(paramID)"
                        }
                    }
                }
                found.append([
                    "id": Int(paramID),
                    "name": name,
                    "value": Double(val),
                    "min": Double(minV),
                    "max": Double(maxV),
                    "default": Double(defV),
                ])
            }
        }
        AudioUnitUninitialize(audioUnit)
        AudioComponentInstanceDispose(audioUnit)

        jsonPrint([
            "ok": true,
            "component": "AUSoundFieldPanner (low-level)",
            "method": "low_level",
            "count": found.count,
            "parameters": found,
        ])
        return
    }

    let unit = try instantiateAVComponent(comp)
    AudioUnitInitialize(unit.audioUnit)

    let params = collectParams(from: unit)
    let limit = parseIntFlag(args, "--limit", defaultValue: 200)
    let payload = params.prefix(max(1, limit)).map { p in
        [
            "id": Int(p.address),
            "identifier": p.identifier,
            "name": p.displayName,
            "value": Double(p.value),
            "min": Double(p.minValue),
            "max": Double(p.maxValue),
        ] as [String: Any]
    }

    jsonPrint([
        "ok": true,
        "component": comp.name,
        "manufacturer": comp.manufacturerName,
        "method": "av_foundation",
        "count": payload.count,
        "parameters": payload,
    ])
}

func runGet(args: [String]) throws {
    guard let paramIDStr = parseFlag(args, "--param-id"),
          let paramID = UInt32(paramIDStr) else {
        throw ToolError.usage("Missing/invalid --param-id <integer>")
    }

    // Use low-level API — more reliable for standalone instantiation
    guard let llComp = findPannerComponentLowLevel() else {
        throw ToolError.componentNotFound("AUSoundFieldPanner not found")
    }
    var au: AudioUnit?
    let newStatus = AudioComponentInstanceNew(llComp, &au)
    guard newStatus == noErr, let audioUnit = au else {
        throw ToolError.instantiateFailed("AudioComponentInstanceNew failed: \(newStatus)")
    }
    AudioUnitInitialize(audioUnit)

    guard let value = getParamLowLevel(au: audioUnit, paramID: AudioUnitParameterID(paramID)) else {
        AudioUnitUninitialize(audioUnit)
        AudioComponentInstanceDispose(audioUnit)
        throw ToolError.parameterNotFound("Param \(paramID) not readable (may not exist)")
    }

    AudioUnitUninitialize(audioUnit)
    AudioComponentInstanceDispose(audioUnit)

    jsonPrint([
        "ok": true,
        "param_id": Int(paramID),
        "value": Double(value),
    ])
}

func runSet(args: [String]) throws {
    guard let paramIDStr = parseFlag(args, "--param-id"),
          let paramID = UInt32(paramIDStr) else {
        throw ToolError.usage("Missing/invalid --param-id <integer>")
    }
    guard let valueStr = parseFlag(args, "--value"),
          let value = Float(valueStr) else {
        throw ToolError.invalidValue("Missing/invalid --value <float>")
    }

    guard let llComp = findPannerComponentLowLevel() else {
        throw ToolError.componentNotFound("AUSoundFieldPanner not found")
    }
    var au: AudioUnit?
    let newStatus = AudioComponentInstanceNew(llComp, &au)
    guard newStatus == noErr, let audioUnit = au else {
        throw ToolError.instantiateFailed("AudioComponentInstanceNew failed: \(newStatus)")
    }
    AudioUnitInitialize(audioUnit)

    let setStatus = setParamLowLevel(au: audioUnit, paramID: AudioUnitParameterID(paramID), value: value)
    let readBack = getParamLowLevel(au: audioUnit, paramID: AudioUnitParameterID(paramID))

    AudioUnitUninitialize(audioUnit)
    AudioComponentInstanceDispose(audioUnit)

    if setStatus != noErr {
        throw ToolError.invalidValue("AudioUnitSetParameter failed: \(setStatus) for param \(paramID)")
    }

    jsonPrint([
        "ok": true,
        "param_id": Int(paramID),
        "requested": Double(value),
        "read_back": readBack.map { Double($0) } as Any,
        "set_status": Int(setStatus),
        "note": "Standalone instance only — does not affect Logic's running audio engine. Use AX/JXA for live control.",
    ])
}

// ── Entry point ──────────────────────────────────────────────────────────────
let args = Array(CommandLine.arguments.dropFirst())
guard let command = args.first else {
    jsonPrint([
        "ok": false,
        "error": "usage",
        "hint": "au_atmos_host <info|scan|get|set> [--param-id N] [--value V] [--limit N]",
    ])
    exit(2)
}

do {
    switch command {
    case "info":
        runInfo()
    case "scan":
        try runScan(args: args)
    case "get":
        try runGet(args: args)
    case "set":
        try runSet(args: args)
    default:
        jsonPrint([
            "ok": false,
            "error": "Unknown command '\(command)'",
            "hint": "au_atmos_host <info|scan|get|set>",
        ])
        exit(2)
    }
} catch let error as ToolError {
    jsonPrint(["ok": false, "error": error.description])
    exit(1)
} catch {
    jsonPrint(["ok": false, "error": error.localizedDescription])
    exit(1)
}
