package com.haedal.interviewhelper.data.repository

import android.content.Context
import android.media.MediaRecorder
import android.os.Build
import com.haedal.interviewhelper.domain.repository.AudioRecorderRepository
import java.io.File

class AudioRecorderRepositoryImpl(
    private val context: Context
) : AudioRecorderRepository {

    private var recorder: MediaRecorder? = null
    private var outputFile: File? = null

    override fun start(fileName: String): File {
        val dir = File(context.filesDir, "recordings")
        if (!dir.exists()) dir.mkdirs()
        // 분석에 실패한 뒤 앱이 종료되면 녹음이 남는다. 새로 녹음하면 더 쓰지 않으므로 지운다
        dir.listFiles()?.forEach { it.delete() }

        val file = File(dir, "$fileName.m4a")
        outputFile = file

        recorder = newRecorder().apply {
            setAudioSource(MediaRecorder.AudioSource.MIC)
            setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
            setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
            // 지정하지 않으면 기기에 따라 8kHz 저음질로 녹음되어 전사와 감정 분석이 나빠진다
            setAudioChannels(1)
            setAudioSamplingRate(44_100)
            setAudioEncodingBitRate(96_000)
            setOutputFile(file.absolutePath)

            prepare()
            start()
        }

        return file
    }

    /** 너무 짧게 녹음해 저장된 데이터가 없으면 null 을 돌려준다. */
    override fun stop(): File? {
        val current = recorder ?: return null
        recorder = null
        val ok = runCatching { current.stop() }.isSuccess
        current.release()
        if (!ok) outputFile?.delete()
        return outputFile.takeIf { ok }
    }

    @Suppress("DEPRECATION")
    private fun newRecorder(): MediaRecorder =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) MediaRecorder(context) else MediaRecorder()
}
