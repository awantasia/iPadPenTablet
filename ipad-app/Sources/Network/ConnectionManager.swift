import Foundation
import Network
import Combine

enum ConnectionMode: String, CaseIterable, Identifiable {
    case usb
    case wifiAuto
    case manualIP

    var id: String { rawValue }

    var title: String {
        switch self {
        case .usb: return "USB"
        case .wifiAuto: return "Wi-Fi Otomatik"
        case .manualIP: return "Manuel IP"
        }
    }
}

final class ConnectionManager: ObservableObject {
    static let udpPort: UInt16 = 9876
    static let usbTcpPort: UInt16 = 9877
    static let bonjourServiceType = "_ipadpen._udp"

    @Published var mode: ConnectionMode = .usb {
        didSet {
            if mode != oldValue {
                reconfigure()
            }
        }
    }
    @Published var manualIP: String = "192.168.1.100"
    @Published var isConnected: Bool = false
    @Published var statusText: String = "Başlatılıyor..."
    @Published var discoveredHosts: [String] = []
    @Published var latencyMs: Double = 0.0

    private let netQueue = DispatchQueue(label: "com.local.ipadpentablet.network", qos: .userInteractive)

    // USB TCP server (iPad listens on 9877, host connects via usbmuxd)
    private var usbListener: NWListener?
    private var usbClient: NWConnection?
    private var usbReceiveBuffer = Data()

    // Wi-Fi Bonjour browser + UDP sender
    private var browser: NWBrowser?
    private var udpConnection: NWConnection?
    private var discoveredEndpoints: [String: NWEndpoint] = [:]

    // Latency ping timer
    private var pingTimer: Timer?
    private var pingSeq: Int16 = 0

    func start() {
        startUSBListener()
        reconfigure()
        startPingTimer()
    }

    func stop() {
        pingTimer?.invalidate()
        pingTimer = nil
        stopBrowser()
        stopUDP()
        stopUSBListener()
    }

    func connectManualIP() {
        let trimmed = manualIP.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            DispatchQueue.main.async {
                self.statusText = "Geçerli bir IP girin"
            }
            return
        }
        guard let port = NWEndpoint.Port(rawValue: Self.udpPort) else { return }
        let endpoint = NWEndpoint.hostPort(host: NWEndpoint.Host(trimmed), port: port)
        openUDP(to: endpoint, label: "Wi-Fi (\(trimmed))")
    }

    func send(_ packet: PenPacket) {
        let data = packet.encode()
        netQueue.async { [weak self] in
            guard let self else { return }
            switch self.mode {
            case .usb:
                if let client = self.usbClient, client.state == .ready {
                    client.send(content: data, completion: .idempotent)
                }
            case .wifiAuto, .manualIP:
                if let udp = self.udpConnection, udp.state == .ready {
                    udp.send(content: data, completion: .idempotent)
                }
            }
        }
    }

    private func reconfigure() {
        stopBrowser()
        stopUDP()

        switch mode {
        case .usb:
            let ready = (usbClient?.state == .ready)
            DispatchQueue.main.async {
                self.isConnected = ready
                self.statusText = ready ? "USB Bağlı" : "USB bekleniyor (9877)"
            }
        case .wifiAuto:
            DispatchQueue.main.async {
                self.isConnected = false
                self.statusText = "Wi-Fi bilgisayar aranıyor..."
            }
            startBrowser()
        case .manualIP:
            connectManualIP()
        }
    }

    // MARK: - USB TCP Listener (port 9877)

    private func startUSBListener() {
        guard usbListener == nil else { return }
        do {
            let tcpOptions = NWProtocolTCP.Options()
            tcpOptions.noDelay = true
            let params = NWParameters(tls: nil, tcp: tcpOptions)
            params.allowLocalEndpointReuse = true
            guard let port = NWEndpoint.Port(rawValue: Self.usbTcpPort) else { return }
            let listener = try NWListener(using: params, on: port)

            listener.newConnectionHandler = { [weak self] conn in
                self?.acceptUSBClient(conn)
            }
            listener.stateUpdateHandler = { [weak self] state in
                guard let self else { return }
                if case .failed = state {
                    DispatchQueue.main.async {
                        if self.mode == .usb {
                            self.isConnected = false
                            self.statusText = "USB sunucu hatası"
                        }
                    }
                }
            }
            listener.start(queue: netQueue)
            usbListener = listener
        } catch {
            DispatchQueue.main.async {
                self.statusText = "USB dinleyici açılamadı"
            }
        }
    }

    private func stopUSBListener() {
        usbClient?.cancel()
        usbClient = nil
        usbListener?.cancel()
        usbListener = nil
        usbReceiveBuffer.removeAll()
    }

    private func acceptUSBClient(_ conn: NWConnection) {
        usbClient?.cancel()
        usbReceiveBuffer.removeAll()
        usbClient = conn

        conn.stateUpdateHandler = { [weak self] state in
            guard let self else { return }
            switch state {
            case .ready:
                DispatchQueue.main.async {
                    if self.mode == .usb {
                        self.isConnected = true
                        self.statusText = "USB Bağlı"
                    }
                }
                self.receiveFromUSB(conn)
            case .failed, .cancelled:
                if self.usbClient === conn {
                    self.usbClient = nil
                }
                DispatchQueue.main.async {
                    if self.mode == .usb {
                        self.isConnected = false
                        self.statusText = "USB bekleniyor (9877)"
                    }
                }
            default:
                break
            }
        }
        conn.start(queue: netQueue)
    }

    private func receiveFromUSB(_ conn: NWConnection) {
        conn.receive(minimumIncompleteLength: 1, maximumLength: 2048) { [weak self] data, _, isComplete, error in
            guard let self else { return }
            if let data, !data.isEmpty {
                self.usbReceiveBuffer.append(data)
                self.drainIncomingBuffer(&self.usbReceiveBuffer)
            }
            if error == nil && !isComplete {
                self.receiveFromUSB(conn)
            }
        }
    }

    // MARK: - Wi-Fi Bonjour Browser

    private func startBrowser() {
        let params = NWParameters.udp
        let browser = NWBrowser(for: .bonjour(type: Self.bonjourServiceType, domain: nil), using: params)
        browser.browseResultsChangedHandler = { [weak self] results, _ in
            guard let self else { return }
            var names: [String] = []
            var endpoints: [String: NWEndpoint] = [:]
            for result in results {
                if case .service(let name, _, _, _) = result.endpoint {
                    names.append(name)
                    endpoints[name] = result.endpoint
                }
            }
            self.discoveredEndpoints = endpoints
            DispatchQueue.main.async {
                self.discoveredHosts = names.sorted()
            }
            if self.mode == .wifiAuto, self.udpConnection == nil, let first = names.sorted().first, let ep = endpoints[first] {
                self.openUDP(to: ep, label: first)
            }
        }
        browser.start(queue: netQueue)
        self.browser = browser
    }

    private func stopBrowser() {
        browser?.cancel()
        browser = nil
        discoveredEndpoints.removeAll()
        DispatchQueue.main.async {
            self.discoveredHosts = []
        }
    }

    func selectDiscoveredHost(_ name: String) {
        guard let ep = discoveredEndpoints[name] else { return }
        openUDP(to: ep, label: name)
    }

    // MARK: - UDP Sender

    private func openUDP(to endpoint: NWEndpoint, label: String) {
        stopUDP()
        let conn = NWConnection(to: endpoint, using: .udp)
        udpConnection = conn

        conn.stateUpdateHandler = { [weak self] state in
            guard let self else { return }
            switch state {
            case .ready:
                DispatchQueue.main.async {
                    self.isConnected = true
                    self.statusText = "\(label)"
                }
                self.receiveFromUDP(conn)
                self.sendPing()
            case .failed:
                DispatchQueue.main.async {
                    self.isConnected = false
                    self.statusText = "UDP bağlantı hatası"
                }
            case .cancelled:
                break
            default:
                break
            }
        }
        conn.start(queue: netQueue)
    }

    private func stopUDP() {
        udpConnection?.cancel()
        udpConnection = nil
    }

    private func receiveFromUDP(_ conn: NWConnection) {
        conn.receiveMessage { [weak self] data, _, _, error in
            guard let self else { return }
            if let data, data.count == PenPacket.packetSize, let pkt = PenPacket.decode(data) {
                self.handleIncomingPacket(pkt)
            }
            if error == nil && self.udpConnection === conn {
                self.receiveFromUDP(conn)
            }
        }
    }

    private func drainIncomingBuffer(_ buffer: inout Data) {
        let size = PenPacket.packetSize
        while buffer.count >= size {
            guard buffer[buffer.startIndex] == PenPacket.magic0,
                  buffer[buffer.index(buffer.startIndex, offsetBy: 1)] == PenPacket.magic1 else {
                buffer.removeFirst()
                continue
            }
            let slice = buffer.prefix(size)
            buffer.removeFirst(size)
            if let pkt = PenPacket.decode(Data(slice)) {
                handleIncomingPacket(pkt)
            }
        }
    }

    private func handleIncomingPacket(_ pkt: PenPacket) {
        if pkt.msgType == .pingPong && pkt.flags == PingFlags.pong.rawValue {
            let nowMs = Float((Date().timeIntervalSince1970.truncatingRemainder(dividingBy: 100000.0)) * 1000.0)
            let rtt = Double(nowMs - pkt.x)
            if rtt >= 0.0 && rtt < 5000.0 {
                DispatchQueue.main.async {
                    self.latencyMs = rtt
                }
            }
        }
    }

    // MARK: - Periodic Ping

    private func startPingTimer() {
        pingTimer?.invalidate()
        pingTimer = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in
            self?.sendPing()
        }
    }

    private func sendPing() {
        guard isConnected else { return }
        pingSeq = (pingSeq &+ 1) & 0x7FFF
        let nowMs = Float((Date().timeIntervalSince1970.truncatingRemainder(dividingBy: 100000.0)) * 1000.0)
        send(PenPacket.makePing(timestampMs: nowMs, seq: pingSeq))
    }
}
