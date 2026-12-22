package com.haedal.interviewhelper.data.remote.response

import com.google.gson.annotations.SerializedName
import kotlinx.serialization.Serializable

@Serializable
data class AnalysisResponse (
    val message: String = "",
    val results: List<ResultItem> = emptyList(),
    val feedback: String = "",
    @SerializedName("feedback_source")
    val feedbackSource: String = ""
)
