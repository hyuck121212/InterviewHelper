package com.haedal.interviewhelper

import com.haedal.interviewhelper.presentation.activity.interview.barLevel
import com.haedal.interviewhelper.presentation.viewmodel.hannWindow
import com.haedal.interviewhelper.presentation.viewmodel.magnitudesDb
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.sin

class AudioVisualizerTest {

    @Test
    fun fftPeakMatchesToneFrequency() {
        val bin = 10  // 44100 / 1024 * 10 = 약 430Hz
        val tone = ShortArray(1024) { (sin(2 * PI * bin * it / 1024) * 16000).toInt().toShort() }
        val db = magnitudesDb(tone, tone.size, hannWindow(1024))
        assertEquals(32, db.size)
        assertEquals(bin, db.indices.maxByOrNull { db[it] })
    }

    @Test
    fun barLevelIsAlwaysDrawable() {
        // 기존 구현은 음수 dB 에서 NaN 이 되어 막대를 그릴 수 없었다
        val silence = magnitudesDb(ShortArray(1024), 1024, hannWindow(1024))
        (silence + listOf(-120f, -30f, 0f, 30f, 80f)).forEach {
            val level = barLevel(it)
            assertTrue("db=$it level=$level", level in 0f..1f)
        }
        assertTrue(barLevel(0f) > barLevel(-20f))
    }
}
