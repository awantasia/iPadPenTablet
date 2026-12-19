import CoreGraphics
import Foundation

enum TiltMath {
    /// Converts Apple Pencil altitude & azimuth angles (radians) into tiltX / tiltY degrees (-90..90).
    /// Matches `host-server/math_utils.py::altitude_azimuth_to_tilt`.
    static func computeTilt(altitude: CGFloat, azimuth: CGFloat) -> (Int16, Int16) {
        let alt = Double(min(max(altitude, 0.0), .pi / 2.0))
        let az = Double(azimuth)

        let cosAlt = cos(alt)
        let vx = cosAlt * cos(az)
        let vy = cosAlt * sin(az)
        let vz = sin(alt)

        let tiltXDeg = atan2(vx, vz) * 180.0 / .pi
        let tiltYDeg = atan2(vy, vz) * 180.0 / .pi

        let tx = Int16(max(-90.0, min(90.0, tiltXDeg.rounded())))
        let ty = Int16(max(-90.0, min(90.0, tiltYDeg.rounded())))
        return (tx, ty)
    }
}
