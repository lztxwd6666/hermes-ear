package org.hermesear.app

import org.junit.Assert.assertEquals
import org.junit.Test

class VoiceGateTest {
    @Test fun shortNoiseAndEndOfSpeech() {
        val gate=VoiceGate()
        repeat(2){ assertEquals(VoiceGate.Step.QUIET,gate.next(2000f)) }
        repeat(50){ assertEquals(VoiceGate.Step.QUIET,gate.next(32f)) }
        repeat(2){ gate.next(2000f) }
        assertEquals(VoiceGate.Step.OPEN,gate.next(2000f))
        repeat(27){ assertEquals(VoiceGate.Step.TALK,gate.next(0f)) }
        assertEquals(VoiceGate.Step.CLOSE,gate.next(0f))
    }
    @Test fun boundLongUtterance() {
        val gate=VoiceGate()
        assertEquals(2,(1..3000).count { gate.next(9000f)==VoiceGate.Step.CLOSE })
    }
}
