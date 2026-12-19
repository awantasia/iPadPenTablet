import SwiftUI

struct ControlBarView: View {
    @ObservedObject var connection: ConnectionManager
    @Binding var pressureCurve: PressureCurve
    @Binding var doubleTapAction: DoubleTapAction
    @Binding var isEraserActive: Bool
    @Binding var visibleShortcuts: [ShortcutID]
    @Binding var barVisible: Bool

    var livePressure: Float
    var tiltX: Int16
    var tiltY: Int16
    var onShortcut: (ShortcutID, Bool, Bool) -> Void

    @State private var showShortcutEditor = false
    @State private var activeHoldIDs: Set<ShortcutID> = []

    var body: some View {
        VStack(spacing: 6) {
            // Row 1: Connection, status, pressure bar, curve, double-tap, hide
            HStack(spacing: 10) {
                Circle()
                    .fill(connection.isConnected ? Color.green : Color.orange)
                    .frame(width: 9, height: 9)

                Picker("Mod", selection: $connection.mode) {
                    ForEach(ConnectionMode.allCases) { mode in
                        Text(mode.title).tag(mode)
                    }
                }
                .pickerStyle(.segmented)
                .frame(maxWidth: 260)

                if connection.mode == .manualIP {
                    TextField("192.168.1.100", text: $connection.manualIP)
                        .textFieldStyle(.roundedBorder)
                        .keyboardType(.decimalPad)
                        .frame(width: 130)
                        .font(.caption.monospaced())
                    Button("Bağlan") {
                        connection.connectManualIP()
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.small)
                } else if connection.mode == .wifiAuto && !connection.discoveredHosts.isEmpty {
                    Menu {
                        ForEach(connection.discoveredHosts, id: \.self) { host in
                            Button(host) {
                                connection.selectDiscoveredHost(host)
                            }
                        }
                    } label: {
                        Text(connection.statusText)
                            .font(.caption.weight(.medium))
                            .lineLimit(1)
                            .foregroundColor(.white)
                    }
                } else {
                    Text(connection.statusText)
                        .font(.caption.weight(.medium))
                        .lineLimit(1)
                        .foregroundColor(.secondary)
                }

                if connection.latencyMs > 0 {
                    Text(String(format: "%.0f ms", connection.latencyMs))
                        .font(.caption2.monospacedDigit())
                        .foregroundColor(.green)
                }

                Spacer(minLength: 6)

                // Live pressure bar
                HStack(spacing: 6) {
                    GeometryReader { geo in
                        ZStack(alignment: .leading) {
                            Capsule()
                                .fill(Color.white.opacity(0.12))
                            Capsule()
                                .fill(isEraserActive ? Color.red : Color.blue)
                                .frame(width: geo.size.width * CGFloat(min(max(livePressure, 0), 1)))
                        }
                    }
                    .frame(width: 72, height: 8)
                    Text("\(Int((livePressure * 100).rounded()))%")
                        .font(.caption2.monospacedDigit())
                        .foregroundColor(.white.opacity(0.85))
                        .frame(width: 32, alignment: .trailing)
                }

                Text("\(tiltX)°,\(tiltY)°")
                    .font(.caption2.monospacedDigit())
                    .foregroundColor(.secondary)
                    .frame(width: 56, alignment: .trailing)

                Picker("Eğri", selection: $pressureCurve) {
                    ForEach(PressureCurve.allCases) { curve in
                        Text(curve.title).tag(curve)
                    }
                }
                .pickerStyle(.menu)
                .tint(.white)

                Picker("Çift Dokunma", selection: $doubleTapAction) {
                    ForEach(DoubleTapAction.allCases) { act in
                        Text("2×: \(act.title)").tag(act)
                    }
                }
                .pickerStyle(.menu)
                .tint(.white)

                Button {
                    withAnimation(.easeInOut(duration: 0.2)) {
                        barVisible = false
                    }
                } label: {
                    Image(systemName: "chevron.up.circle.fill")
                        .font(.title3)
                        .foregroundColor(.white.opacity(0.8))
                }
                .accessibilityLabel("Kontrol çubuğunu gizle")
            }

            // Row 2: Customizable Blender & drawing shortcuts
            HStack(spacing: 6) {
                Button {
                    isEraserActive.toggle()
                } label: {
                    Label(isEraserActive ? "Silgi" : "Kalem", systemImage: isEraserActive ? "eraser.fill" : "pencil.tip")
                        .font(.caption.weight(.semibold))
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(isEraserActive ? Color.red.opacity(0.85) : Color.blue.opacity(0.35))
                        .foregroundColor(.white)
                        .cornerRadius(6)
                }

                Divider()
                    .frame(height: 18)
                    .background(Color.white.opacity(0.2))

                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(visibleShortcuts) { sid in
                            shortcutButton(for: sid)
                        }
                    }
                }

                Button {
                    showShortcutEditor.toggle()
                } label: {
                    Image(systemName: "slider.horizontal.3")
                        .font(.caption)
                        .padding(6)
                        .background(Color.white.opacity(0.1))
                        .foregroundColor(.white)
                        .cornerRadius(6)
                }
                .popover(isPresented: $showShortcutEditor) {
                    ShortcutPickerPopover(visibleShortcuts: $visibleShortcuts)
                }
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(.ultraThinMaterial.opacity(0.92))
        .background(Color(red: 0.08, green: 0.09, blue: 0.12).opacity(0.85))
        .overlay(
            Rectangle()
                .frame(height: 1)
                .foregroundColor(Color.white.opacity(0.12)),
            alignment: .bottom
        )
    }

    @ViewBuilder
    private func shortcutButton(for sid: ShortcutID) -> some View {
        let isActive = activeHoldIDs.contains(sid)
        if sid.isHoldable {
            Button {
                if isActive {
                    activeHoldIDs.remove(sid)
                    onShortcut(sid, false, true)
                } else {
                    activeHoldIDs.insert(sid)
                    onShortcut(sid, true, true)
                }
            } label: {
                Text(sid.label)
                    .font(.caption.weight(.medium))
                    .padding(.horizontal, 10)
                    .padding(.vertical, 5)
                    .background(isActive ? Color.blue : Color.white.opacity(0.12))
                    .foregroundColor(.white)
                    .cornerRadius(6)
            }
        } else {
            Button {
                onShortcut(sid, true, false)
            } label: {
                Text(sid.label)
                    .font(.caption.weight(.medium))
                    .padding(.horizontal, 10)
                    .padding(.vertical, 5)
                    .background(Color.white.opacity(0.12))
                    .foregroundColor(.white)
                    .cornerRadius(6)
            }
        }
    }
}

private struct ShortcutPickerPopover: View {
    @Binding var visibleShortcuts: [ShortcutID]

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Görünen Kısayollar")
                .font(.headline)
                .padding(.bottom, 4)

            ForEach(ShortcutID.allCases) { sid in
                Toggle(sid.label, isOn: Binding(
                    get: { visibleShortcuts.contains(sid) },
                    set: { enabled in
                        if enabled {
                            if !visibleShortcuts.contains(sid) {
                                visibleShortcuts.append(sid)
                            }
                        } else {
                            visibleShortcuts.removeAll { $0 == sid }
                        }
                    }
                ))
            }
        }
        .padding()
        .frame(width: 240)
    }
}
