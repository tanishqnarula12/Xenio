// While XENIO works on your screen: a living glow around the screen's edge, a glass line at the top saying what it is
// doing, and XENIO's own cursor gliding to where it acts. All of it on a see-through layer that never takes a click and
// is left out of screen captures: your mouse and keyboard stay yours, and XENIO's own look at the screen sees your apps.
import Cocoa
import QuartzCore

final class AuraOverlay {
    private var window: NSPanel?
    private let root = CALayer()
    private let rim = CALayer()             // the gradient, shown only along the edge
    private let spin = CAGradientLayer()    // a conic gradient that turns slowly under the rim's mask
    private let ring = CAShapeLayer()       // the rim's mask: a thin rounded stroke along the screen's edge
    private let halo = CALayer()            // the aura: the same turning colours, soft and wide inside the edge, breathing
    private let haloSpin = CAGradientLayer()
    private let haloMask = CAShapeLayer()   // a stroke with a deep shadow: masks take its shadow too, so the glow fades softly inwards
    private let comet = CAGradientLayer()   // a bright streak running round the edge, faster than the colours turn
    private let cometRim = CALayer()
    private let cometMask = CAShapeLayer()
    private let dust = CAEmitterLayer()     // stardust drifting off the edge
    private let island = Island()            // the notch grows into a black island: what XENIO is doing, and Stop
    var onStop: (() -> Void)? { get { island.onStop } set { island.onStop = newValue } }
    var onAnswer: ((String, Bool) -> Void)? { get { island.onAnswer } set { island.onAnswer = newValue } }

    /// Phantom Mode's offer on the island at the notch: where you are looking, whatever app is in front. Go or Not now.
    func offer(id: String, text: String, seconds: Double) {
        guard let screen = screenForAura() else { return }
        island.offer(id: id, text: text, seconds: seconds, on: screen)
    }

    func endOffer() {
        island.endOffer()
        if !on { island.hide() }
    }
    private let cursor = CALayer()
    private let arrow = CAShapeLayer()
    private let tag = CATextLayer()
    private var cursorShown = false
    private(set) var on = false

    private let colors: [CGColor] = [
        NSColor(calibratedRed: 0.66, green: 0.78, blue: 1.0, alpha: 1).cgColor,
        NSColor(calibratedRed: 0.58, green: 0.47, blue: 1.0, alpha: 1).cgColor,
        NSColor(calibratedRed: 0.36, green: 0.86, blue: 1.0, alpha: 1).cgColor,
        NSColor(calibratedRed: 1.0, green: 0.55, blue: 0.86, alpha: 1).cgColor,
        NSColor(calibratedRed: 0.66, green: 0.78, blue: 1.0, alpha: 1).cgColor,
    ]

    // MARK: the glow

    /// Whether the glow around the screen's edge is drawn (XENIO_AURA_GLOW=0 turns it off). The cursor and the island
    /// (what XENIO is doing, with Stop) always show: they are how you see it working.
    var glowOn = true

    func show(label: String, glow: Bool = true) {
        let panel = window ?? makeWindow()
        setLabel(label)
        glowOn = glow
        for layer in [rim, halo, cometRim] { layer.isHidden = !glow }  // the edge glow only; ring is its mask
        guard !on else { return }
        on = true
        if let screen = screenForAura() { place(panel, on: screen) }
        island.show(on: panel.screen ?? screenForAura() ?? NSScreen.main!, label: label)
        panel.alphaValue = 0
        panel.orderFrontRegardless()
        let surge = CABasicAnimation(keyPath: "lineWidth")  // it comes on with a surge: the rim flares wide and settles
        surge.fromValue = 14
        surge.toValue = 3
        surge.duration = 0.9
        surge.timingFunction = CAMediaTimingFunction(controlPoints: 0.2, 0.9, 0.25, 1)
        ring.add(surge, forKey: "surge")
        let flare = CABasicAnimation(keyPath: "lineWidth")  // and keeps breathing a little while XENIO works
        flare.fromValue = 2.5
        flare.toValue = 4
        flare.duration = 1.8
        flare.autoreverses = true
        flare.repeatCount = .infinity
        flare.beginTime = CACurrentMediaTime() + 0.9
        flare.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
        ring.add(flare, forKey: "flare")
        NSAnimationContext.runAnimationGroup { ctx in
            ctx.duration = 0.45
            ctx.timingFunction = CAMediaTimingFunction(controlPoints: 0.2, 0.9, 0.25, 1)
            panel.animator().alphaValue = 1
        }
        dust.birthRate = glowOn ? 1 : 0
    }

    func hide() {
        guard on, let panel = window else { return }
        on = false
        dust.birthRate = 0
        hideCursor()
        island.hide()
        NSAnimationContext.runAnimationGroup({ ctx in
            ctx.duration = 0.5
            panel.animator().alphaValue = 0
        }, completionHandler: { [weak self] in
            guard let self, !self.on else { return }
            panel.orderOut(nil)
        })
    }

    func setLabel(_ label: String) {
        island.setLabel(label)
    }

    private func screenForAura() -> NSScreen? {
        let mouse = NSEvent.mouseLocation
        return NSScreen.screens.first { NSMouseInRect(mouse, $0.frame, false) } ?? NSScreen.main
    }

    private func makeWindow() -> NSPanel {
        let panel = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 400, height: 300), styleMask: [.borderless, .nonactivatingPanel],
                            backing: .buffered, defer: false)
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.ignoresMouseEvents = true
        panel.level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.overlayWindow)))
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        panel.sharingType = .none  // not in screenshots: XENIO's own look at the screen sees your apps, not its glow
        let content = NSView(frame: panel.contentRect(forFrameRect: panel.frame))
        content.wantsLayer = true
        content.layer = root
        panel.contentView = content

        spin.type = .conic
        spin.colors = colors
        spin.startPoint = CGPoint(x: 0.5, y: 0.5)
        spin.endPoint = CGPoint(x: 0.5, y: 0)
        rim.addSublayer(spin)
        ring.fillColor = nil
        ring.strokeColor = NSColor.white.cgColor
        ring.lineWidth = 3  // a crisp thin rim; the glow inside it carries the colour
        rim.mask = ring
        haloSpin.type = .conic
        haloSpin.colors = colors
        haloSpin.startPoint = CGPoint(x: 0.5, y: 0.5)
        haloSpin.endPoint = CGPoint(x: 0.5, y: 0)
        halo.addSublayer(haloSpin)
        haloMask.fillColor = nil
        haloMask.strokeColor = NSColor.white.withAlphaComponent(0.6).cgColor
        haloMask.lineWidth = 8
        haloMask.shadowColor = NSColor.white.cgColor
        haloMask.shadowRadius = 34  // a soft glow fading into the screen, not a band
        haloMask.shadowOpacity = 1
        haloMask.shadowOffset = .zero
        halo.mask = haloMask
        halo.opacity = 0.85
        comet.type = .conic
        comet.colors = [NSColor.white.withAlphaComponent(0).cgColor, NSColor.white.withAlphaComponent(0).cgColor,
                        NSColor.white.withAlphaComponent(0.95).cgColor, NSColor.white.withAlphaComponent(0).cgColor]
        comet.locations = [0, 0.86, 0.97, 1]
        comet.startPoint = CGPoint(x: 0.5, y: 0.5)
        comet.endPoint = CGPoint(x: 0.5, y: 0)
        cometRim.addSublayer(comet)
        cometMask.fillColor = nil
        cometMask.strokeColor = NSColor.white.cgColor
        cometMask.lineWidth = 3.5
        cometMask.shadowColor = NSColor.white.cgColor
        cometMask.shadowRadius = 10
        cometMask.shadowOpacity = 1
        cometMask.shadowOffset = .zero
        cometRim.mask = cometMask
        cometRim.compositingFilter = "screenBlendMode"
        root.addSublayer(halo)
        root.addSublayer(rim)
        root.addSublayer(cometRim)

        let cell = CAEmitterCell()
        cell.contents = Self.sparkle()
        cell.birthRate = 40
        cell.lifetime = 2.6
        cell.lifetimeRange = 1.2
        cell.velocity = 28
        cell.velocityRange = 18
        cell.emissionRange = .pi * 2
        cell.scale = 0.15
        cell.scaleRange = 0.1
        cell.scaleSpeed = -0.03
        cell.alphaSpeed = -0.38
        cell.color = colors[0]
        cell.redRange = 0.25
        cell.greenRange = 0.2
        cell.blueRange = 0.1
        dust.emitterCells = [cell]
        dust.emitterShape = .rectangle
        dust.emitterMode = .outline
        dust.renderMode = .additive
        dust.birthRate = 0
        root.addSublayer(dust)

        buildCursor()
        root.addSublayer(cursor)
        window = panel
        startMotion()
        return panel
    }

    private func place(_ panel: NSPanel, on screen: NSScreen) {
        panel.setFrame(screen.frame, display: false)
        let bounds = CGRect(origin: .zero, size: screen.frame.size)
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        root.frame = bounds
        rim.frame = bounds
        let side = hypot(bounds.width, bounds.height)
        spin.bounds = CGRect(x: 0, y: 0, width: side, height: side)
        spin.position = CGPoint(x: bounds.midX, y: bounds.midY)
        let edge = CGPath(roundedRect: bounds.insetBy(dx: 1.75, dy: 1.75), cornerWidth: 12, cornerHeight: 12, transform: nil)
        ring.frame = bounds
        ring.path = edge
        halo.frame = bounds
        haloSpin.bounds = spin.bounds
        haloSpin.position = spin.position
        haloMask.frame = bounds
        haloMask.path = CGPath(roundedRect: bounds.insetBy(dx: 2, dy: 2), cornerWidth: 12, cornerHeight: 12, transform: nil)
        cometRim.frame = bounds
        comet.bounds = spin.bounds
        comet.position = spin.position
        cometMask.frame = bounds
        cometMask.path = edge
        dust.frame = bounds
        dust.emitterPosition = CGPoint(x: bounds.midX, y: bounds.midY)
        dust.emitterSize = bounds.size
        CATransaction.commit()
    }

    private func startMotion() {
        let turn = CABasicAnimation(keyPath: "transform.rotation.z")
        turn.fromValue = 0
        turn.toValue = -Double.pi * 2
        turn.duration = 7
        turn.repeatCount = .infinity
        spin.add(turn, forKey: "turn")
        haloSpin.add(turn, forKey: "turn")
        let run = CABasicAnimation(keyPath: "transform.rotation.z")
        run.fromValue = 0
        run.toValue = -Double.pi * 2
        run.duration = 3.2
        run.repeatCount = .infinity
        comet.add(run, forKey: "run")
        let breathe = CABasicAnimation(keyPath: "opacity")
        breathe.fromValue = 0.5
        breathe.toValue = 1
        breathe.duration = 1.8
        breathe.autoreverses = true
        breathe.repeatCount = .infinity
        breathe.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
        halo.add(breathe, forKey: "breathe")
    }

    static func sparkle() -> CGImage? {
        let size = 24
        guard let ctx = CGContext(data: nil, width: size, height: size, bitsPerComponent: 8, bytesPerRow: 0,
                                  space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
        let gradient = CGGradient(colorsSpace: CGColorSpaceCreateDeviceRGB(),
                                  colors: [CGColor(gray: 1, alpha: 1), CGColor(gray: 1, alpha: 0)] as CFArray, locations: [0, 1])!
        let c = CGPoint(x: size / 2, y: size / 2)
        ctx.drawRadialGradient(gradient, startCenter: c, startRadius: 0, endCenter: c, endRadius: CGFloat(size) / 2, options: [])
        return ctx.makeImage()
    }

    // MARK: XENIO's cursor

    private func buildCursor() {
        let path = CGMutablePath()  // a classic pointer, its tip at (0, 0) and pointing up-left (layer y runs up)
        path.move(to: .zero)
        path.addLine(to: CGPoint(x: 0, y: -19))
        path.addLine(to: CGPoint(x: 4.6, y: -14.6))
        path.addLine(to: CGPoint(x: 7.8, y: -21.6))
        path.addLine(to: CGPoint(x: 10.8, y: -20.2))
        path.addLine(to: CGPoint(x: 7.7, y: -13.4))
        path.addLine(to: CGPoint(x: 13.6, y: -13.4))
        path.closeSubpath()
        arrow.path = path
        // black, with a crisp white edge and a soft glow: it reads on a white page and on a dark one alike
        arrow.fillColor = NSColor(calibratedWhite: 0.04, alpha: 1).cgColor
        arrow.strokeColor = NSColor.white.cgColor
        arrow.lineWidth = 1.8
        arrow.lineJoin = .round
        arrow.shadowColor = colors[2]
        arrow.shadowRadius = 7
        arrow.shadowOpacity = 0.95
        arrow.shadowOffset = .zero
        arrow.setAffineTransform(CGAffineTransform(scaleX: 1.2, y: 1.2))
        cursor.addSublayer(arrow)
        tag.string = "XENIO"
        tag.font = NSFont.systemFont(ofSize: 10, weight: .bold)
        tag.fontSize = 10
        tag.alignmentMode = .center
        tag.foregroundColor = NSColor.white.cgColor
        tag.backgroundColor = NSColor(calibratedWhite: 0.05, alpha: 0.94).cgColor
        tag.borderColor = colors[2].copy(alpha: 0.9)
        tag.borderWidth = 1
        tag.shadowColor = colors[2]
        tag.shadowRadius = 5
        tag.shadowOpacity = 0.7
        tag.shadowOffset = .zero
        tag.cornerRadius = 7
        tag.frame = CGRect(x: 12, y: -36, width: 46, height: 15)
        tag.contentsScale = NSScreen.main?.backingScaleFactor ?? 2
        cursor.addSublayer(tag)
        cursor.opacity = 0
    }

    /// Glides to a place on the screen (screen pixels from the top-left of the main display, as XENIO's hands report
    /// them) and shows what it does there: a ripple for a press, an outline for typing, a soft sweep for reading.
    /// `fast`: the real-time agent acts within milliseconds, so its cursor lands in about a quarter of a second
    /// (a stiff, well-damped spring) instead of the leisurely glide used to narrate slower work.
    func moveCursor(x: CGFloat, y: CGFloat, w: CGFloat, h: CGFloat, action: String, fast: Bool = false) {
        if !on { show(label: "") }
        guard let panel = window else { return }
        let primary = NSScreen.screens.first?.frame.height ?? panel.frame.height
        let global = CGPoint(x: x + w / 2, y: primary - (y + h / 2))
        if !NSMouseInRect(global, panel.frame, false), let screen = NSScreen.screens.first(where: { NSMouseInRect(global, $0.frame, false) }) {
            place(panel, on: screen)  // it works on another display: the glow, and the island, follow it there
            island.show(on: screen, label: "")
        }
        let local = CGPoint(x: global.x - panel.frame.minX, y: global.y - panel.frame.minY)
        let box = CGRect(x: x - panel.frame.minX, y: primary - y - h - panel.frame.minY, width: w, height: h)
        let from = cursorShown ? (cursor.presentation()?.position ?? cursor.position)
                               : CGPoint(x: panel.frame.width / 2, y: panel.frame.height * 0.18)
        let glide = CASpringAnimation(keyPath: "position")
        glide.fromValue = NSValue(point: from)
        glide.toValue = NSValue(point: local)
        glide.damping = fast ? 34 : 17
        glide.stiffness = fast ? 520 : 140
        glide.mass = 1
        glide.duration = glide.settlingDuration
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        cursor.position = local
        CATransaction.commit()
        cursor.add(glide, forKey: "glide")
        if !cursorShown {
            cursorShown = true
            let appear = CABasicAnimation(keyPath: "opacity")
            appear.fromValue = 0
            appear.toValue = 1
            appear.duration = 0.3
            cursor.opacity = 1
            cursor.add(appear, forKey: "appear")
        }
        let arrive = fast ? min(0.2, glide.settlingDuration * 0.4) : min(0.55, glide.settlingDuration * 0.45)
        DispatchQueue.main.asyncAfter(deadline: .now() + arrive) { [weak self] in
            guard let self, self.on else { return }
            switch action {
            case "type": self.outline(box)
            case "read": self.sweep(box)
            default: self.ripple(at: local)
            }
        }
    }

    func hideCursor() {
        guard cursorShown else { return }
        cursorShown = false
        let fade = CABasicAnimation(keyPath: "opacity")
        fade.fromValue = cursor.presentation()?.opacity ?? 1
        fade.toValue = 0
        fade.duration = 0.3
        cursor.opacity = 0
        cursor.add(fade, forKey: "fade")
    }

    private func ripple(at point: CGPoint) {
        let ring = CAShapeLayer()
        ring.path = CGPath(ellipseIn: CGRect(x: -16, y: -16, width: 32, height: 32), transform: nil)
        ring.position = point
        ring.fillColor = colors[2].copy(alpha: 0.22)
        ring.strokeColor = NSColor(calibratedWhite: 0.05, alpha: 0.9).cgColor  // dark edge: seen on light pages too
        ring.lineWidth = 2.2
        ring.shadowColor = colors[2]
        ring.shadowRadius = 6
        ring.shadowOpacity = 0.9
        ring.shadowOffset = .zero
        root.insertSublayer(ring, below: cursor)
        let grow = CABasicAnimation(keyPath: "transform.scale")
        grow.fromValue = 0.3
        grow.toValue = 1.7
        let fade = CABasicAnimation(keyPath: "opacity")
        fade.fromValue = 1
        fade.toValue = 0
        let both = CAAnimationGroup()
        both.animations = [grow, fade]
        both.duration = 0.55
        both.timingFunction = CAMediaTimingFunction(controlPoints: 0.2, 0.9, 0.25, 1)
        ring.opacity = 0
        ring.add(both, forKey: "ripple")
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { ring.removeFromSuperlayer() }
    }

    private func outline(_ box: CGRect) {
        guard box.width > 4, box.height > 4 else { return ripple(at: CGPoint(x: box.midX, y: box.midY)) }
        let frame = CAShapeLayer()
        frame.path = CGPath(roundedRect: box.insetBy(dx: -4, dy: -4), cornerWidth: 8, cornerHeight: 8, transform: nil)
        frame.fillColor = colors[0].copy(alpha: 0.06)
        frame.strokeColor = colors[0]
        frame.lineWidth = 2
        frame.shadowColor = colors[0]
        frame.shadowRadius = 10
        frame.shadowOpacity = 0.8
        frame.shadowOffset = .zero
        root.insertSublayer(frame, below: cursor)
        let fade = CAKeyframeAnimation(keyPath: "opacity")
        fade.values = [0, 1, 1, 0]
        fade.keyTimes = [0, 0.15, 0.75, 1]
        fade.duration = 1.4
        frame.opacity = 0
        frame.add(fade, forKey: "fade")
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.45) { frame.removeFromSuperlayer() }
    }

    private func sweep(_ box: CGRect) {
        guard box.width > 40, box.height > 40 else { return }
        let band = CAGradientLayer()
        band.colors = [colors[0].copy(alpha: 0)!, colors[0].copy(alpha: 0.16)!, colors[0].copy(alpha: 0)!]
        band.frame = CGRect(x: box.minX, y: box.maxY - 60, width: box.width, height: 60)
        root.insertSublayer(band, below: cursor)
        let down = CABasicAnimation(keyPath: "position.y")
        down.fromValue = box.maxY - 30
        down.toValue = box.minY + 30
        down.duration = 1.1
        down.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
        band.position.y = box.minY + 30
        band.add(down, forKey: "sweep")
        let fade = CAKeyframeAnimation(keyPath: "opacity")
        fade.values = [0, 1, 1, 0]
        fade.keyTimes = [0, 0.15, 0.8, 1]
        fade.duration = 1.1
        band.opacity = 0
        band.add(fade, forKey: "fade")
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.15) { band.removeFromSuperlayer() }
    }
}


/// The notch grows into a black island while XENIO works, like the iPhone's: a swirl of XENIO's particles on one side,
/// what it is doing on the other, and Stop. It is the one part of the glow that takes a click. Without a notch it is a
/// black pill at the top middle of the screen.
final class Island {
    var onStop: (() -> Void)?
    var onAnswer: ((String, Bool) -> Void)?
    private var offerId: String?
    private var offerTimer: Timer?
    private var notNow: NSButton?
    private var panel: NSPanel?
    private let shape = CAShapeLayer()
    private let swirl = CAEmitterLayer()
    private let core = CALayer()
    private var text: NSTextField?
    private var stop: NSButton?
    private var label = ""
    private var notch = CGRect.zero  // in the panel's coordinates: where the camera is, kept clear
    private let pad: CGFloat = 24     // room for the glow under it
    private let tint = NSColor(calibratedRed: 0.66, green: 0.78, blue: 1.0, alpha: 1).cgColor
    private let violet = NSColor(calibratedRed: 0.58, green: 0.47, blue: 1.0, alpha: 1).cgColor

    func show(on screen: NSScreen, label: String) {
        let panel = self.panel ?? make()
        let (frame, notch, height) = layout(on: screen)
        self.notch = notch
        let wasHidden = !panel.isVisible
        panel.setFrame(frame, display: false)
        let bounds = CGRect(origin: .zero, size: frame.size)
        let body = CGRect(x: pad, y: bounds.height - height, width: bounds.width - 2 * pad, height: height)
        let full = Self.islandPath(body, radius: height / 2)
        let closed = Self.islandPath(notch.width > 0 ? notch : CGRect(x: bounds.midX - 50, y: body.minY, width: 100, height: height), radius: height / 2)
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        shape.frame = bounds
        shape.path = full
        swirl.frame = bounds
        swirl.emitterPosition = CGPoint(x: body.minX + height * 0.75, y: body.midY)
        core.position = swirl.emitterPosition
        CATransaction.commit()
        if let text {
            text.frame = NSRect(x: body.minX + height * 1.45, y: body.minY + (height - 16) / 2, width: max(40, body.width - height * 1.45 - 74), height: 16)
        }
        stop?.frame = NSRect(x: body.maxX - 64, y: body.minY + (height - 22) / 2, width: 56, height: 22)
        notNow?.frame = NSRect(x: body.maxX - 64 - 74, y: body.minY + (height - 22) / 2, width: 68, height: 22)
        if offerId != nil, let text { text.frame.size.width = max(40, text.frame.width - 74) }
        setLabel(label)
        guard wasHidden else { return }
        panel.alphaValue = 1
        panel.orderFrontRegardless()
        let grow = CASpringAnimation(keyPath: "path")  // out of the notch, with a little overshoot
        grow.fromValue = closed
        grow.toValue = full
        grow.damping = 16
        grow.stiffness = 220
        grow.duration = grow.settlingDuration
        shape.add(grow, forKey: "grow")
        swirl.birthRate = 1
        for view in [text, stop].compactMap({ $0 }) {
            view.alphaValue = 0
            NSAnimationContext.runAnimationGroup { ctx in
                ctx.duration = 0.35
                ctx.timingFunction = CAMediaTimingFunction(controlPoints: 0.2, 0.9, 0.25, 1)
                view.animator().alphaValue = 1
            }
        }
        let burst = swirl.emitterCells?.first?.birthRate ?? 40
        swirl.setValue(burst * 4, forKeyPath: "emitterCells.swirl.birthRate")  // a burst as it opens
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { [weak self] in
            self?.swirl.setValue(burst, forKeyPath: "emitterCells.swirl.birthRate")
        }
    }

    func hide() {
        guard let panel, panel.isVisible else { return }
        if offerId != nil { return }  // an offer waiting for an answer stays
        swirl.birthRate = 0
        let back = CABasicAnimation(keyPath: "path")  // back into the notch
        back.fromValue = shape.presentation()?.path ?? shape.path
        let height = shape.bounds.height > 0 ? (panel.frame.height - pad) : 32
        back.toValue = Self.islandPath(notch.width > 0 ? notch : CGRect(x: shape.bounds.midX - 50, y: shape.bounds.height - height, width: 100, height: height), radius: height / 2)
        back.duration = 0.3
        back.timingFunction = CAMediaTimingFunction(controlPoints: 0.4, 0, 0.7, 0.2)
        back.fillMode = .forwards
        back.isRemovedOnCompletion = false
        shape.add(back, forKey: "back")
        for view in [text, stop].compactMap({ $0 }) {
            NSAnimationContext.runAnimationGroup { ctx in ctx.duration = 0.15; view.animator().alphaValue = 0 }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.32) { [weak self] in
            guard let self, self.swirl.birthRate == 0 else { return }
            panel.orderOut(nil)
            self.shape.removeAnimation(forKey: "back")
        }
    }

    func setLabel(_ label: String) {
        let words = label.isEmpty ? "XENIO is working" : label
        guard words != self.label, let text else { return }
        self.label = words
        let fade = CATransition()
        fade.type = .fade
        fade.duration = 0.2
        text.layer?.add(fade, forKey: "fade")
        text.stringValue = words
    }

    @objc private func pressedStop() {
        if let id = offerId {  // on an offer this button is Go
            endOffer()
            setLabel("Starting Phantom Mode")
            onAnswer?(id, true)
            return
        }
        onStop?()
    }

    @objc private func pressedNotNow() {
        guard let id = offerId else { return }
        endOffer()
        hide()
        onAnswer?(id, false)
    }

    func offer(id: String, text: String, seconds: Double, on screen: NSScreen) {
        offerId = id
        let deadline = Date().addingTimeInterval(seconds)
        show(on: screen, label: "")
        styleStop(go: true)
        notNow?.isHidden = false
        offerTimer?.invalidate()
        let tick = { [weak self] in
            guard let self, self.offerId == id else { return }
            let left = Int(ceil(deadline.timeIntervalSinceNow))
            if left <= 0 {
                self.endOffer()
                self.hide()
                return
            }
            self.setLabel("\(text) · \(left)s")
        }
        tick()
        offerTimer = Timer.scheduledTimer(withTimeInterval: 0.25, repeats: true) { _ in tick() }
    }

    func endOffer() {
        offerTimer?.invalidate()
        offerTimer = nil
        offerId = nil
        notNow?.isHidden = true
        styleStop(go: false)
    }

    private func styleStop(go: Bool) {
        guard let stop else { return }
        let title = go ? "Go" : "Stop"
        stop.attributedTitle = NSAttributedString(string: title, attributes: [.foregroundColor: NSColor.white, .font: NSFont.systemFont(ofSize: 11.5, weight: .bold)])
        stop.layer?.backgroundColor = go ? NSColor(calibratedRed: 0.58, green: 0.47, blue: 1.0, alpha: 1).cgColor : NSColor.white.withAlphaComponent(0.16).cgColor
        stop.setAccessibilityLabel(go ? "Go Phantom" : "Stop XENIO")
        stop.toolTip = go ? "Start Phantom Mode" : "Stop what XENIO is doing (or press Esc, or say \"Xenio stop\")"
    }

    /// (frame, the notch in the panel, the island's height) on this screen.
    private func layout(on screen: NSScreen) -> (NSRect, CGRect, CGFloat) {
        var height: CGFloat = 32
        var notchMinX = screen.frame.midX, notchMaxX = screen.frame.midX
        if #available(macOS 12.0, *), screen.safeAreaInsets.top > 0,
           let left = screen.auxiliaryTopLeftArea, let right = screen.auxiliaryTopRightArea {
            height = screen.safeAreaInsets.top
            notchMinX = left.maxX
            notchMaxX = right.minX
        }
        let wing: CGFloat = 150
        let width = (notchMaxX - notchMinX) + 2 * wing
        let midX = (notchMinX + notchMaxX) / 2
        let frame = NSRect(x: (midX - width / 2 - pad).rounded(), y: screen.frame.maxY - height - pad, width: width + 2 * pad, height: height + pad)
        let notch = notchMaxX > notchMinX
            ? CGRect(x: notchMinX - frame.minX, y: pad, width: notchMaxX - notchMinX, height: height) : .zero
        return (frame, notch, height)
    }

    /// Flat along the top of the screen (it hangs from the edge, as the notch does), round at the bottom.
    private static func islandPath(_ r: CGRect, radius: CGFloat) -> CGPath {
        let p = CGMutablePath()
        let rad = min(radius, r.height, r.width / 2)
        p.move(to: CGPoint(x: r.minX, y: r.maxY))
        p.addLine(to: CGPoint(x: r.maxX, y: r.maxY))
        p.addLine(to: CGPoint(x: r.maxX, y: r.minY + rad))
        p.addArc(tangent1End: CGPoint(x: r.maxX, y: r.minY), tangent2End: CGPoint(x: r.maxX - rad, y: r.minY), radius: rad)
        p.addLine(to: CGPoint(x: r.minX + rad, y: r.minY))
        p.addArc(tangent1End: CGPoint(x: r.minX, y: r.minY), tangent2End: CGPoint(x: r.minX, y: r.minY + rad), radius: rad)
        p.closeSubpath()
        return p
    }

    private func make() -> NSPanel {
        let panel = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 400, height: 60), styleMask: [.borderless, .nonactivatingPanel],
                            backing: .buffered, defer: false)
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.overlayWindow)) + 1)
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        panel.sharingType = .none
        panel.becomesKeyOnlyIfNeeded = true
        let content = NSView(frame: panel.contentRect(forFrameRect: panel.frame))
        content.wantsLayer = true
        panel.contentView = content
        shape.fillColor = NSColor.black.cgColor
        shape.shadowColor = tint
        shape.shadowRadius = 20
        shape.shadowOpacity = 0.85
        shape.shadowOffset = CGSize(width: 0, height: -2)
        content.layer?.addSublayer(shape)
        let breathe = CAKeyframeAnimation(keyPath: "shadowColor")
        breathe.values = [tint, violet, tint]
        breathe.duration = 3.2
        breathe.repeatCount = .infinity
        shape.add(breathe, forKey: "breathe")

        let cell = CAEmitterCell()
        cell.name = "swirl"
        cell.contents = AuraOverlay.sparkle()
        cell.birthRate = 40
        cell.lifetime = 0.9
        cell.velocity = 9
        cell.velocityRange = 6
        cell.emissionRange = .pi * 2
        cell.spin = 3
        cell.spinRange = 4
        cell.scale = 0.12
        cell.scaleRange = 0.08
        cell.alphaSpeed = -1.1
        cell.color = tint
        cell.redRange = 0.3
        cell.greenRange = 0.2
        swirl.emitterCells = [cell]
        swirl.emitterShape = .circle
        swirl.emitterSize = CGSize(width: 9, height: 9)
        swirl.renderMode = .additive
        swirl.birthRate = 0
        content.layer?.addSublayer(swirl)
        core.bounds = CGRect(x: 0, y: 0, width: 8, height: 8)
        core.cornerRadius = 4
        core.backgroundColor = tint
        core.shadowColor = tint
        core.shadowRadius = 6
        core.shadowOpacity = 1
        core.shadowOffset = .zero
        let pulse = CABasicAnimation(keyPath: "transform.scale")
        pulse.fromValue = 0.7
        pulse.toValue = 1.25
        pulse.duration = 0.8
        pulse.autoreverses = true
        pulse.repeatCount = .infinity
        core.add(pulse, forKey: "pulse")
        content.layer?.addSublayer(core)

        let text = NSTextField(labelWithString: "XENIO is working")
        text.font = .systemFont(ofSize: 12, weight: .semibold)
        text.textColor = NSColor.white.withAlphaComponent(0.92)
        text.lineBreakMode = .byTruncatingTail
        text.wantsLayer = true
        content.addSubview(text)
        self.text = text
        let stop = NSButton(title: "Stop", target: self, action: #selector(pressedStop))
        stop.isBordered = false
        stop.wantsLayer = true
        stop.layer?.cornerRadius = 11
        stop.layer?.backgroundColor = NSColor.white.withAlphaComponent(0.16).cgColor
        stop.attributedTitle = NSAttributedString(string: "Stop", attributes: [.foregroundColor: NSColor.white, .font: NSFont.systemFont(ofSize: 11.5, weight: .semibold)])
        stop.toolTip = "Stop what XENIO is doing (or press Esc, or say \"Xenio stop\")"
        stop.setAccessibilityLabel("Stop XENIO")
        content.addSubview(stop)
        self.stop = stop
        let later = NSButton(title: "Not now", target: self, action: #selector(pressedNotNow))
        later.isBordered = false
        later.wantsLayer = true
        later.layer?.cornerRadius = 11
        later.layer?.backgroundColor = NSColor.white.withAlphaComponent(0.12).cgColor
        later.attributedTitle = NSAttributedString(string: "Not now", attributes: [.foregroundColor: NSColor.white.withAlphaComponent(0.85), .font: NSFont.systemFont(ofSize: 11.5, weight: .semibold)])
        later.setAccessibilityLabel("Not now")
        later.isHidden = true
        content.addSubview(later)
        self.notNow = later
        self.panel = panel
        return panel
    }
}
