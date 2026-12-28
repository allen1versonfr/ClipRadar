// jsdom has no canvas: drawing is checked in a real browser (tests/test_web_settings.py), so a
// canvas here just has no context, like a browser with canvas off.
HTMLCanvasElement.prototype.getContext = (() => null) as typeof HTMLCanvasElement.prototype.getContext

// Motion's slides and fades finish at once here: tests check what's shown, not how it got there (a real browser plays them).
import { MotionGlobalConfig } from 'motion/react'
MotionGlobalConfig.skipAnimations = true
