package com.haedal.interviewhelper

import android.Manifest
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.rule.GrantPermissionRule
import com.haedal.interviewhelper.presentation.activity.onboarding.OnboardingActivity
import org.junit.Assume.assumeFalse
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** 기기 저장 모드에서 온보딩부터 면접 화면까지의 흐름. 분석 서버는 필요하지 않다. */
@OptIn(ExperimentalTestApi::class)
@RunWith(AndroidJUnit4::class)
class AppFlowTest {

    @get:Rule(order = 0)
    val permission: GrantPermissionRule = GrantPermissionRule.grant(Manifest.permission.RECORD_AUDIO)

    @get:Rule(order = 1)
    val compose = createEmptyComposeRule()

    @Before
    fun cleanLocalData() {
        assumeFalse("팀 Firebase에 테스트 데이터를 쓰지 않는다", BuildConfig.USE_FIREBASE)
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        File(context.filesDir, "local").deleteRecursively()
    }

    @Test
    fun signUpSelectQuestionAndOpenInterview() {
        ActivityScenario.launch(OnboardingActivity::class.java).use {
            compose.onNodeWithText("Skip").performClick()
            compose.waitUntilAtLeastOneExists(hasText("시작하기"), 10_000)
            compose.onNodeWithText("시작하기").performClick()

            // 잘못된 입력은 이유를 알려 준다
            compose.waitUntilAtLeastOneExists(hasText("비밀번호 확인"), 10_000)
            compose.onNodeWithText("이름").performTextInput("tester")
            compose.onNodeWithText("이메일").performTextInput("not-an-email")
            signUpButton().performScrollTo().performClick()
            compose.onNodeWithText("올바른 이메일을 입력해 주세요.").performScrollTo().assertIsDisplayed()

            compose.onNodeWithText("not-an-email").performTextInput("@example.com")
            compose.onNodeWithText("비밀번호").performTextInput("test-pass")
            compose.onNodeWithText("비밀번호 확인").performTextInput("test-pass")
            signUpButton().performScrollTo().performClick()

            // 홈: 길게 눌러 질문 선택 → 면접 화면
            compose.waitUntilAtLeastOneExists(hasText("tester 님, 안녕하세요", substring = true), 15_000)
            compose.onNodeWithText("지원 동기를 말해주세요.").performTouchInput { longClick() }
            compose.onNodeWithText("인터뷰 시작하기").performClick()
            compose.waitUntilAtLeastOneExists(hasText("\u201c지원 동기를 말해주세요.\u201d"), 10_000)
            compose.onNodeWithContentDescription("녹음 버튼").assertIsDisplayed()
            compose.onNodeWithText("00:00").assertIsDisplayed()
        }
    }

    private fun signUpButton() = compose.onNode(
        hasText("회원가입") and androidx.compose.ui.test.hasClickAction()
    )
}
