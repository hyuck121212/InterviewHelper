package com.haedal.interviewhelper.data.repository

import com.google.gson.Gson
import com.google.gson.reflect.TypeToken
import com.haedal.interviewhelper.data.local.DefaultContents
import com.haedal.interviewhelper.data.local.FeedbackResult
import com.haedal.interviewhelper.domain.repository.AuthRepository
import com.haedal.interviewhelper.domain.repository.ContentRepository
import com.haedal.interviewhelper.domain.repository.RecordRepository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Calendar
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.PBEKeySpec

/*
Firebase 설정 없이도 앱의 모든 흐름을 실행할 수 있게 하는 기기 저장 구현.
앱 전용 저장소에만 기록하며 다른 기기와 동기화되지 않는다.
 */

private data class LocalAccount(val name: String = "", val salt: String = "", val hash: String = "")
private data class LocalUsers(val current: String? = null, val accounts: Map<String, LocalAccount> = emptyMap())

class LocalAuthRepository(private val file: File) : AuthRepository {

    private val gson = Gson()

    private fun read(): LocalUsers =
        runCatching { gson.fromJson(file.readText(), LocalUsers::class.java) }.getOrNull() ?: LocalUsers()

    private fun write(users: LocalUsers) {
        file.parentFile?.mkdirs()
        file.writeText(gson.toJson(users))
    }

    val currentEmail: String? get() = read().current
    override val isLoggedIn: Boolean get() = currentEmail != null
    override val supportsGoogle = false

    override suspend fun login(email: String, password: String) = withContext(Dispatchers.IO) {
        val users = read()
        val key = email.trim().lowercase()
        val account = users.accounts[key]
        val ok = account != null &&
            MessageDigest.isEqual(hash(password, account.salt.hexToBytes()).toByteArray(), account.hash.toByteArray())
        if (!ok) throw IllegalArgumentException("이메일 또는 비밀번호가 올바르지 않습니다.")
        write(users.copy(current = key))
    }

    override suspend fun signUp(email: String, password: String, name: String) = withContext(Dispatchers.IO) {
        val users = read()
        val key = email.trim().lowercase()
        if (key in users.accounts) throw IllegalArgumentException("이미 가입된 이메일입니다.")
        val salt = ByteArray(16).also { SecureRandom().nextBytes(it) }
        val account = LocalAccount(name.trim(), salt.toHex(), hash(password, salt))
        write(LocalUsers(current = key, accounts = users.accounts + (key to account)))
    }

    override suspend fun signInWithGoogle(idToken: String, name: String, email: String) =
        throw UnsupportedOperationException("Google 로그인은 Firebase 설정이 필요합니다.")

    override suspend fun userName(): String = withContext(Dispatchers.IO) {
        read().let { it.accounts[it.current]?.name }?.ifBlank { null } ?: "사용자"
    }

    override fun signOut() = write(read().copy(current = null))

    private fun hash(password: String, salt: ByteArray): String =
        SecretKeyFactory.getInstance("PBKDF2WithHmacSHA1")
            .generateSecret(PBEKeySpec(password.toCharArray(), salt, 60_000, 256)).encoded.toHex()

    private fun ByteArray.toHex() = joinToString("") { "%02x".format(it) }
    private fun String.hexToBytes() = chunked(2).map { it.toInt(16).toByte() }.toByteArray()
}

class LocalRecordRepository(
    private val dir: File,
    private val currentUser: () -> String?
) : RecordRepository {

    private val gson = Gson()
    private val lock = Mutex()

    private fun fileOf(user: String): File {
        val id = MessageDigest.getInstance("SHA-256").digest(user.toByteArray()).take(8).joinToString("") { "%02x".format(it) }
        return File(dir, "records_$id.json")
    }

    private fun read(file: File): List<FeedbackResult> =
        if (!file.exists()) emptyList()
        else gson.fromJson(file.readText(), object : TypeToken<List<FeedbackResult>>() {}.type) ?: emptyList()

    private suspend fun update(change: (List<FeedbackResult>) -> List<FeedbackResult>) = withContext(Dispatchers.IO) {
        val user = currentUser() ?: throw IllegalStateException("로그인이 필요합니다.")
        lock.withLock {
            dir.mkdirs()
            val file = fileOf(user)
            file.writeText(gson.toJson(change(read(file))))
        }
    }

    override suspend fun save(result: FeedbackResult) =
        update { list -> list.filter { it.timestamp != result.timestamp } + result }

    override suspend fun delete(timestamp: Long) = update { list -> list.filter { it.timestamp != timestamp } }

    override suspend fun recent(): List<FeedbackResult> = withContext(Dispatchers.IO) {
        val user = currentUser() ?: return@withContext emptyList()
        lock.withLock { read(fileOf(user)) }.sortedByDescending { it.timestamp }
    }
}

class LocalContentRepository : ContentRepository {
    override suspend fun dailyQuestion(): String {
        val day = Calendar.getInstance().get(Calendar.DAY_OF_YEAR)
        return DefaultContents.dailyQuestions[day % DefaultContents.dailyQuestions.size]
    }

    override suspend fun popularQuestions() = DefaultContents.popularQuestions
    override suspend fun contents() = DefaultContents.contents
}
