import SwiftUI
import UIKit

struct ContentView: View {
    @StateObject private var connection = ConnectionManager()

    @State private var barVisible = true
    @State private var pressureCurve: PressureCurve = .linear
    @State private var doubleTapAction: DoubleTapAction = .eraser
    @State private var isEraserActive = false
    @State private var livePressure: Float = 0.0
    @State private var tiltX: Int16 = 0
    @State private var tiltY: Int16 = 0
    @State private var visibleShortcuts: [ShortcutID] = [
        .undo, .redo, .shift, .ctrlCmd, .altOpt, .middleMouse, .space, .brushDown, .brushUp
    ]

    var body: some View {
        ZStack(alignment: .top) {
            PencilCanvasView(
                pressureCurve: pressureCurve,
                isEraserActive: isEraserActive,
                doubleTapAction: doubleTapAction,
                onPenPacket: { packet in
                    connection.send(packet)
                },
                onPressureUpdate: { pressure, tx, ty, _ in
                    livePressure = pressure
                    tiltX = tx
                    tiltY = ty
                },
                onDoubleTap: {
                    switch doubleTapAction {
                    case .eraser:
                        isEraserActive.toggle()
                    case .undo:
                        connection.send(PenPacket.makeShortcut(id: .undo, pressed: true, isHold: false))
                    }
                }
            )
            .ignoresSafeArea()

            if barVisible {
                ControlBarView(
                    connection: connection,
                    pressureCurve: $pressureCurve,
                    doubleTapAction: $doubleTapAction,
                    isEraserActive: $isEraserActive,
                    visibleShortcuts: $visibleShortcuts,
                    barVisible: $barVisible,
                    livePressure: livePressure,
                    tiltX: tiltX,
                    tiltY: tiltY,
                    onShortcut: { sid, pressed, isHold in
                        connection.send(PenPacket.makeShortcut(id: sid, pressed: pressed, isHold: isHold))
                    }
                )
                .transition(.move(edge: .top).combined(with: .opacity))
            } else {
                HStack {
                    Spacer()
                    Button {
                        withAnimation(.easeInOut(duration: 0.2)) {
                            barVisible = true
                        }
                    } label: {
                        HStack(spacing: 6) {
                            Circle()
                                .fill(connection.isConnected ? Color.green : Color.orange)
                                .frame(width: 8, height: 8)
                            Image(systemName: "chevron.down")
                                .font(.caption.bold())
                                .foregroundColor(.white)
                        }
                        .padding(.horizontal, 12)
                        .padding(.vertical, 6)
                        .background(Color.black.opacity(0.6))
                        .cornerRadius(16)
                    }
                    .padding(.top, 8)
                    .padding(.trailing, 14)
                    .accessibilityLabel("Kontrol çubuğunu göster")
                }
            }
        }
        .preferredColorScheme(.dark)
        .statusBarHidden(true)
        .onAppear {
            UIApplication.shared.isIdleTimerDisabled = true
            connection.start()
        }
        .onDisappear {
            UIApplication.shared.isIdleTimerDisabled = false
            connection.stop()
        }
    }
}
