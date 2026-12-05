// The menu bar look shared by fkit's apps: a word, then optionally a sparkline and a dot,
// drawn as one template image so macOS tints it for light, dark and highlighted menu bars.
import AppKit

func menuBarImage(_ word: String, spark: [Double] = [], dot: Bool = false) -> NSImage {
    let text = NSAttributedString(string: word, attributes: [
        .font: NSFont.monospacedDigitSystemFont(ofSize: 13, weight: .medium),
        .foregroundColor: NSColor.black, .kern: 0.3])
    let h: CGFloat = 18, tw = ceil(text.size().width)
    let sw: CGFloat = spark.count > 1 ? 30 : 0, gap: CGFloat = sw > 0 ? 5 : 0, dw: CGFloat = dot ? 8 : 0
    let pad: CGFloat = sw > 0 && !dot ? 2 : 0   // room for the end dot
    let img = NSImage(size: NSSize(width: tw + gap + sw + dw + pad, height: h), flipped: false) { _ in
        text.draw(at: NSPoint(x: 0, y: (h - text.size().height) / 2))
        if sw > 0 {   // word-sized line from zero to the window's max, last value marked
            let hi = max(spark.max() ?? 0, 1e-9), x0 = tw + gap, lo: CGFloat = 4.5, band: CGFloat = 9
            let pt = { (i: Int) in NSPoint(x: x0 + sw * CGFloat(i) / CGFloat(spark.count - 1), y: lo + band * CGFloat(spark[i] / hi)) }
            let line = NSBezierPath(); line.move(to: pt(0))
            for i in 1..<spark.count { line.line(to: pt(i)) }
            line.lineWidth = 1.25; line.lineJoinStyle = .round; line.lineCapStyle = .round
            NSColor.black.setStroke(); line.stroke()
            let e = pt(spark.count - 1)
            NSColor.black.setFill(); NSBezierPath(ovalIn: NSRect(x: e.x - 1.75, y: e.y - 1.75, width: 3.5, height: 3.5)).fill()
        }
        if dot {
            NSColor.black.setFill()
            NSBezierPath(ovalIn: NSRect(x: tw + gap + sw + 3.5, y: h / 2 - 2.25, width: 4.5, height: 4.5)).fill()
        }
        return true
    }
    img.isTemplate = true
    img.accessibilityDescription = word
    return img
}
