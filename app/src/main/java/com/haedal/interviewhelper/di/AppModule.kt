package com.haedal.interviewhelper.di

import android.content.Context
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.database.FirebaseDatabase
import com.haedal.interviewhelper.BuildConfig
import com.haedal.interviewhelper.data.remote.ApiService
import com.haedal.interviewhelper.data.remote.RetrofitInstance
import com.haedal.interviewhelper.data.repository.AudioRecorderRepositoryImpl
import com.haedal.interviewhelper.data.repository.AudioUploadRepositoryImpl
import com.haedal.interviewhelper.data.repository.FirebaseAuthRepository
import com.haedal.interviewhelper.data.repository.FirebaseContentRepository
import com.haedal.interviewhelper.data.repository.FirebaseRecordRepository
import com.haedal.interviewhelper.data.repository.LocalAuthRepository
import com.haedal.interviewhelper.data.repository.LocalContentRepository
import com.haedal.interviewhelper.data.repository.LocalRecordRepository
import com.haedal.interviewhelper.domain.repository.AudioRecorderRepository
import com.haedal.interviewhelper.domain.repository.AudioUploadRepository
import com.haedal.interviewhelper.domain.repository.AuthRepository
import com.haedal.interviewhelper.domain.repository.ContentRepository
import com.haedal.interviewhelper.domain.repository.RecordRepository
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import java.io.File
import javax.inject.Singleton

@Module
@InstallIn(SingletonComponent::class)
object AppModule {

    // Firebase 설정이 없으면 기기 저장 구현을 사용한다 (interviewhelper.useFirebase)
    @Provides
    @Singleton
    fun provideAuthRepository(@ApplicationContext context: Context): AuthRepository =
        if (BuildConfig.USE_FIREBASE) FirebaseAuthRepository(FirebaseAuth.getInstance(), FirebaseDatabase.getInstance())
        else LocalAuthRepository(File(context.filesDir, "local/users.json"))

    @Provides
    @Singleton
    fun provideRecordRepository(
        @ApplicationContext context: Context,
        auth: AuthRepository
    ): RecordRepository =
        if (BuildConfig.USE_FIREBASE) FirebaseRecordRepository(FirebaseAuth.getInstance(), FirebaseDatabase.getInstance())
        else LocalRecordRepository(File(context.filesDir, "local")) { (auth as LocalAuthRepository).currentEmail }

    @Provides
    @Singleton
    fun provideContentRepository(): ContentRepository =
        if (BuildConfig.USE_FIREBASE) FirebaseContentRepository(FirebaseDatabase.getInstance())
        else LocalContentRepository()

    @Provides
    fun provideApiService(): ApiService = RetrofitInstance.api

    @Provides
    fun provideAudioRepository(
        apiService: ApiService
    ): AudioUploadRepository = AudioUploadRepositoryImpl(apiService)

    @Provides
    @Singleton
    fun provideAudioRecorderRepository(
        @ApplicationContext context: Context
    ): AudioRecorderRepository {
        return AudioRecorderRepositoryImpl(context)
    }

}
