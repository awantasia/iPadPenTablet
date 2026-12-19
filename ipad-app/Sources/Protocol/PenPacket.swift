import Foundation

/// Fixed 20-byte little-endian binary protocol shared with `host-server/protocol.py`.
/// Layout:
/// - Bytes 0..1: magic ("IP")
/// - Byte  2   : msg_type (0=pen, 1=shortcut, 2=ping/pong)
/// - Byte  3   : flags
/// - Bytes 4..7: x (Float32 LE)
/// - Bytes 8..11: y (Float32 LE)
/// - Bytes 12..15: pressure (Float32 LE)
/// - Bytes 16..17: tilt_x (Int16 LE)
/// - Bytes 18..19: tilt_y (Int16 LE)
enum MsgType: UInt8 {
    case pen = 0
    case shortcut = 1
    case pingPong = 2
}

struct PenFlags: OptionSet {
    let rawValue: UInt8

    static let contact   = PenFlags(rawValue: 1 << 0)
    static let hover     = PenFlags(rawValue: 1 << 1)
    static let eraser    = PenFlags(rawValue: 1 << 2)
    static let barrelBtn = PenFlags(rawValue: 1 << 3)
    static let doubleTap = PenFlags(rawValue: 1 << 4)
}

struct ShortcutFlags: OptionSet {
    let rawValue: UInt8

    static let pressed = ShortcutFlags(rawValue: 1 << 0)
    static let isHold  = ShortcutFlags(rawValue: 1 << 1)
}

enum PingFlags: UInt8 {
    case ping = 0
    case pong = 1
}

enum ShortcutID: Int16, CaseIterable, Identifiable {
    case undo = 1
    case redo = 2
    case shift = 3
    case ctrlCmd = 4
    case altOpt = 5
    case middleMouse = 6
    case space = 7
    case brushDown = 8
    case brushUp = 9
    case rightMouse = 10

    var id: Int16 { rawValue }

    var label: String {
        switch self {
        case .undo: return "Geri Al"
        case .redo: return "İleri Al"
        case .shift: return "Shift"
        case .ctrlCmd: return "Ctrl/⌘"
        case .altOpt: return "Alt/⌥"
        case .middleMouse: return "Orta"
        case .rightMouse: return "Sağ"
        case .space: return "Space"
        case .brushDown: return "Fırça -"
        case .brushUp: return "Fırça +"
        }
    }

    var isHoldable: Bool {
        switch self {
        case .shift, .ctrlCmd, .altOpt, .middleMouse, .rightMouse, .space:
            return true
        case .undo, .redo, .brushDown, .brushUp:
            return false
        }
    }
}

enum PressureCurve: String, CaseIterable, Identifiable {
    case soft
    case linear
    case hard

    var id: String { rawValue }

    var title: String {
        switch self {
        case .soft: return "Yumuşak"
        case .linear: return "Doğrusal"
        case .hard: return "Sert"
        }
    }

    func apply(_ value: Float) -> Float {
        let clamped = min(max(value, 0.0), 1.0)
        if clamped == 0.0 || clamped == 1.0 { return clamped }
        switch self {
        case .soft: return powf(clamped, 0.65)
        case .linear: return clamped
        case .hard: return powf(clamped, 1.6)
        }
    }
}

struct PenPacket {
    static let magic0: UInt8 = 0x49 // 'I'
    static let magic1: UInt8 = 0x50 // 'P'
    static let packetSize: Int = 20

    var msgType: MsgType
    var flags: UInt8
    var x: Float
    var y: Float
    var pressure: Float
    var tiltX: Int16
    var tiltY: Int16

    func encode() -> Data {
        var data = Data(capacity: Self.packetSize)
        data.append(Self.magic0)
        data.append(Self.magic1)
        data.append(msgType.rawValue)
        data.append(flags)

        var fx = x.isFinite ? x : 0.0
        var fy = y.isFinite ? y : 0.0
        var fp = pressure.isFinite ? pressure : 0.0
        var tx = tiltX
        var ty = tiltY

        if msgType == .pen {
            fx = min(max(fx, 0.0), 1.0)
            fy = min(max(fy, 0.0), 1.0)
            fp = min(max(fp, 0.0), 1.0)
            tx = min(max(tx, -90), 90)
            ty = min(max(ty, -90), 90)
        }

        appendLE(&data, fx.bitPattern)
        appendLE(&data, fy.bitPattern)
        appendLE(&data, fp.bitPattern)
        appendLE(&data, UInt16(bitPattern: tx))
        appendLE(&data, UInt16(bitPattern: ty))
        return data
    }

    static func decode(_ data: Data) -> PenPacket? {
        guard data.count == packetSize else { return nil }
        let bytes = [UInt8](data)
        guard bytes[0] == magic0, bytes[1] == magic1 else { return nil }
        guard let type = MsgType(rawValue: bytes[2]) else { return nil }

        let xBits = readUInt32LE(bytes, offset: 4)
        let yBits = readUInt32LE(bytes, offset: 8)
        let pBits = readUInt32LE(bytes, offset: 12)
        let tx = Int16(bitPattern: readUInt16LE(bytes, offset: 16))
        let ty = Int16(bitPattern: readUInt16LE(bytes, offset: 18))

        return PenPacket(
            msgType: type,
            flags: bytes[3],
            x: Float(bitPattern: xBits),
            y: Float(bitPattern: yBits),
            pressure: Float(bitPattern: pBits),
            tiltX: tx,
            tiltY: ty
        )
    }

    static func makePen(
        x: Float,
        y: Float,
        pressure: Float,
        tiltX: Int16,
        tiltY: Int16,
        flags: PenFlags
    ) -> PenPacket {
        PenPacket(
            msgType: .pen,
            flags: flags.rawValue,
            x: x,
            y: y,
            pressure: pressure,
            tiltX: tiltX,
            tiltY: tiltY
        )
    }

    static func makeShortcut(id: ShortcutID, pressed: Bool, isHold: Bool) -> PenPacket {
        var f: ShortcutFlags = []
        if pressed { f.insert(.pressed) }
        if isHold { f.insert(.isHold) }
        return PenPacket(
            msgType: .shortcut,
            flags: f.rawValue,
            x: 0,
            y: 0,
            pressure: 0,
            tiltX: id.rawValue,
            tiltY: 0
        )
    }

    static func makePing(timestampMs: Float, seq: Int16) -> PenPacket {
        PenPacket(
            msgType: .pingPong,
            flags: PingFlags.ping.rawValue,
            x: timestampMs,
            y: 0,
            pressure: 0,
            tiltX: seq,
            tiltY: 0
        )
    }

    static func makePong(timestampMs: Float, seq: Int16) -> PenPacket {
        PenPacket(
            msgType: .pingPong,
            flags: PingFlags.pong.rawValue,
            x: timestampMs,
            y: 0,
            pressure: 0,
            tiltX: seq,
            tiltY: 0
        )
    }

    private func appendLE(_ data: inout Data, _ value: UInt32) {
        var le = value.littleEndian
        withUnsafeBytes(of: &le) { data.append(contentsOf: $0) }
    }

    private func appendLE(_ data: inout Data, _ value: UInt16) {
        var le = value.littleEndian
        withUnsafeBytes(of: &le) { data.append(contentsOf: $0) }
    }

    private static func readUInt32LE(_ b: [UInt8], offset: Int) -> UInt32 {
        UInt32(b[offset])
            | (UInt32(b[offset + 1]) << 8)
            | (UInt32(b[offset + 2]) << 16)
            | (UInt32(b[offset + 3]) << 24)
    }

    private static func readUInt16LE(_ b: [UInt8], offset: Int) -> UInt16 {
        UInt16(b[offset]) | (UInt16(b[offset + 1]) << 8)
    }
}
