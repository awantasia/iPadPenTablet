import SwiftUI
import UIKit

enum DoubleTapAction: String, CaseIterable, Identifiable {
    case eraser
    case undo

    var id: String { rawValue }

    var title: String {
        switch self {
        case .eraser: return "Silgi"
        case .undo: return "Geri Al"
        }
    }
}

struct PencilCanvasView: UIViewRepresentable {
    var pressureCurve: PressureCurve
    var isEraserActive: Bool
    var doubleTapAction: DoubleTapAction
    var onPenPacket: (PenPacket) -> Void
    var onPressureUpdate: (Float, Int16, Int16, Bool) -> Void
    var onDoubleTap: () -> Void

    func makeUIView(context: Context) -> PencilSurfaceUIView {
        let view = PencilSurfaceUIView()
        view.backgroundColor = UIColor(red: 0.07, green: 0.08, blue: 0.10, alpha: 1.0)
        view.isMultipleTouchEnabled = true
        view.isExclusiveTouch = true
        view.configureCallbacks(
            onPenPacket: onPenPacket,
            onPressureUpdate: onPressureUpdate,
            onDoubleTap: onDoubleTap
        )
        return view
    }

    func updateUIView(_ uiView: PencilSurfaceUIView, context: Context) {
        uiView.pressureCurve = pressureCurve
        uiView.isEraserActive = isEraserActive
        uiView.doubleTapAction = doubleTapAction
        uiView.configureCallbacks(
            onPenPacket: onPenPacket,
            onPressureUpdate: onPressureUpdate,
            onDoubleTap: onDoubleTap
        )
    }
}

final class PencilSurfaceUIView: UIView, UIPencilInteractionDelegate {
    var pressureCurve: PressureCurve = .linear
    var isEraserActive: Bool = false
    var doubleTapAction: DoubleTapAction = .eraser

    private var onPenPacket: ((PenPacket) -> Void)?
    private var onPressureUpdate: ((Float, Int16, Int16, Bool) -> Void)?
    private var onDoubleTap: (() -> Void)?

    private var hoverPoint: CGPoint?
    private var isCurrentlyTouching = false
    private var lastTouchPoint: CGPoint?
    private var strokeTrail: [CGPoint] = []
    private var trailClearWorkItem: DispatchWorkItem?
    private var lastHUDUpdate: CFTimeInterval = 0

    override init(frame: CGRect) {
        super.init(frame: frame)
        setupRecognizers()
    }

    required init?(coder: NSCoder) {
        super.init(coder: coder)
        setupRecognizers()
    }

    func configureCallbacks(
        onPenPacket: @escaping (PenPacket) -> Void,
        onPressureUpdate: @escaping (Float, Int16, Int16, Bool) -> Void,
        onDoubleTap: @escaping () -> Void
    ) {
        self.onPenPacket = onPenPacket
        self.onPressureUpdate = onPressureUpdate
        self.onDoubleTap = onDoubleTap
    }

    private func setupRecognizers() {
        let hover = UIHoverGestureRecognizer(target: self, action: #selector(handleHover(_:)))
        hover.allowedTouchTypes = [NSNumber(value: UITouch.TouchType.pencil.rawValue)]
        addGestureRecognizer(hover)

        let pencilInteraction = UIPencilInteraction()
        pencilInteraction.delegate = self
        addInteraction(pencilInteraction)
    }

    // MARK: - Drawing (subtle grid + hover crosshair + ephemeral trail)

    override func draw(_ rect: CGRect) {
        guard let ctx = UIGraphicsGetCurrentContext() else { return }

        // Subtle alignment grid
        ctx.setStrokeColor(UIColor(white: 1.0, alpha: 0.045).cgColor)
        ctx.setLineWidth(1.0)
        let step: CGFloat = 64.0
        var x: CGFloat = step
        while x < bounds.width {
            ctx.move(to: CGPoint(x: x, y: 0))
            ctx.addLine(to: CGPoint(x: x, y: bounds.height))
            x += step
        }
        var y: CGFloat = step
        while y < bounds.height {
            ctx.move(to: CGPoint(x: 0, y: y))
            ctx.addLine(to: CGPoint(x: bounds.width, y: y))
            y += step
        }
        ctx.strokePath()

        // Active area border
        ctx.setStrokeColor(UIColor(red: 0.23, green: 0.51, blue: 0.96, alpha: 0.25).cgColor)
        ctx.setLineWidth(1.5)
        ctx.stroke(bounds.insetBy(dx: 2, dy: 2))

        // Fleeting stroke trail for tactile feedback
        if strokeTrail.count > 1 {
            let trailColor = isEraserActive
                ? UIColor(red: 0.94, green: 0.36, blue: 0.36, alpha: 0.35)
                : UIColor(red: 0.23, green: 0.51, blue: 0.96, alpha: 0.35)
            ctx.setStrokeColor(trailColor.cgColor)
            ctx.setLineWidth(2.0)
            ctx.setLineCap(.round)
            ctx.setLineJoin(.round)
            ctx.move(to: strokeTrail[0])
            for pt in strokeTrail.dropFirst() {
                ctx.addLine(to: pt)
            }
            ctx.strokePath()
        }

        // Hover / contact crosshair cursor
        if let pt = lastTouchPoint ?? hoverPoint {
            let r: CGFloat = isCurrentlyTouching ? 10 : 14
            let ringColor = isEraserActive
                ? UIColor(red: 0.94, green: 0.36, blue: 0.36, alpha: 0.85)
                : (isCurrentlyTouching
                    ? UIColor(red: 0.23, green: 0.51, blue: 0.96, alpha: 0.9)
                    : UIColor(white: 1.0, alpha: 0.55))
            ctx.setStrokeColor(ringColor.cgColor)
            ctx.setLineWidth(1.5)
            ctx.strokeEllipse(in: CGRect(x: pt.x - r, y: pt.y - r, width: r * 2, height: r * 2))
        }
    }

    // MARK: - Helpers

    private func normalized(_ point: CGPoint) -> (Float, Float) {
        let w = max(bounds.width, 1.0)
        let h = max(bounds.height, 1.0)
        let nx = Float(min(max(point.x / w, 0.0), 1.0))
        let ny = Float(min(max(point.y / h, 0.0), 1.0))
        return (nx, ny)
    }

    private func emitHUD(pressure: Float, tiltX: Int16, tiltY: Int16, inContact: Bool, force: Bool = false) {
        let now = CACurrentMediaTime()
        if force || now - lastHUDUpdate >= 0.033 {
            lastHUDUpdate = now
            onPressureUpdate?(pressure, tiltX, tiltY, inContact)
        }
    }

    private func scheduleTrailClear() {
        trailClearWorkItem?.cancel()
        let item = DispatchWorkItem { [weak self] in
            self?.strokeTrail.removeAll()
            self?.setNeedsDisplay()
        }
        trailClearWorkItem = item
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35, execute: item)
    }

    private func sendTouchSample(_ touch: UITouch, isContact: Bool, isHover: Bool) {
        let pt = touch.location(in: self)
        let (nx, ny) = normalized(pt)

        let rawForce: Float
        if isContact && touch.maximumPossibleForce > 0 {
            rawForce = Float(touch.force / touch.maximumPossibleForce)
        } else {
            rawForce = 0.0
        }
        let curvedForce = isContact ? pressureCurve.apply(rawForce) : 0.0

        let azimuth = touch.azimuthAngle(in: self)
        let (tx, ty) = TiltMath.computeTilt(altitude: touch.altitudeAngle, azimuth: azimuth)

        var flags: PenFlags = []
        if isContact { flags.insert(.contact) }
        if isHover || isContact { flags.insert(.hover) }
        if isEraserActive { flags.insert(.eraser) }

        let packet = PenPacket.makePen(
            x: nx,
            y: ny,
            pressure: curvedForce,
            tiltX: tx,
            tiltY: ty,
            flags: flags
        )
        onPenPacket?(packet)
        emitHUD(pressure: curvedForce, tiltX: tx, tiltY: ty, inContact: isContact, force: !isContact)
    }

    // MARK: - Palm-rejected Touch Handling (Apple Pencil ONLY)

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        let pencilTouches = touches.filter { $0.type == .pencil }
        guard !pencilTouches.isEmpty else { return }

        trailClearWorkItem?.cancel()
        strokeTrail.removeAll()
        isCurrentlyTouching = true

        for touch in pencilTouches {
            let samples = event?.coalescedTouches(for: touch) ?? [touch]
            for sample in samples {
                let pt = sample.location(in: self)
                lastTouchPoint = pt
                strokeTrail.append(pt)
                sendTouchSample(sample, isContact: true, isHover: true)
            }
        }
        setNeedsDisplay()
    }

    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        let pencilTouches = touches.filter { $0.type == .pencil }
        guard !pencilTouches.isEmpty else { return }

        for touch in pencilTouches {
            let samples = event?.coalescedTouches(for: touch) ?? [touch]
            for sample in samples {
                let pt = sample.location(in: self)
                lastTouchPoint = pt
                strokeTrail.append(pt)
                if strokeTrail.count > 120 {
                    strokeTrail.removeFirst(strokeTrail.count - 120)
                }
                sendTouchSample(sample, isContact: true, isHover: true)
            }
        }
        setNeedsDisplay()
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        let pencilTouches = touches.filter { $0.type == .pencil }
        guard !pencilTouches.isEmpty else { return }

        isCurrentlyTouching = false
        for touch in pencilTouches {
            lastTouchPoint = nil
            sendTouchSample(touch, isContact: false, isHover: true)
        }
        scheduleTrailClear()
        setNeedsDisplay()
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        let pencilTouches = touches.filter { $0.type == .pencil }
        guard !pencilTouches.isEmpty else { return }

        isCurrentlyTouching = false
        for touch in pencilTouches {
            lastTouchPoint = nil
            sendTouchSample(touch, isContact: false, isHover: false)
        }
        scheduleTrailClear()
        setNeedsDisplay()
    }

    // MARK: - Apple Pencil Hover

    @objc private func handleHover(_ recognizer: UIHoverGestureRecognizer) {
        let pt = recognizer.location(in: self)
        let (nx, ny) = normalized(pt)

        var tx: Int16 = 0
        var ty: Int16 = 0
        if #available(iOS 16.1, *) {
            let az = recognizer.azimuthAngle(in: self)
            (tx, ty) = TiltMath.computeTilt(altitude: recognizer.altitudeAngle, azimuth: az)
        }

        switch recognizer.state {
        case .began, .changed:
            hoverPoint = pt
            if !isCurrentlyTouching {
                var flags: PenFlags = [.hover]
                if isEraserActive { flags.insert(.eraser) }
                let packet = PenPacket.makePen(
                    x: nx,
                    y: ny,
                    pressure: 0.0,
                    tiltX: tx,
                    tiltY: ty,
                    flags: flags
                )
                onPenPacket?(packet)
                emitHUD(pressure: 0.0, tiltX: tx, tiltY: ty, inContact: false)
            }
        case .ended, .cancelled:
            hoverPoint = nil
            if !isCurrentlyTouching {
                var flags: PenFlags = []
                if isEraserActive { flags.insert(.eraser) }
                let packet = PenPacket.makePen(
                    x: nx,
                    y: ny,
                    pressure: 0.0,
                    tiltX: 0,
                    tiltY: 0,
                    flags: flags
                )
                onPenPacket?(packet)
                emitHUD(pressure: 0.0, tiltX: 0, tiltY: 0, inContact: false, force: true)
            }
        default:
            break
        }
        setNeedsDisplay()
    }

    // MARK: - UIPencilInteractionDelegate (Double-tap / Squeeze)

    func pencilInteractionDidTap(_ interaction: UIPencilInteraction) {
        onDoubleTap?()
    }
}
