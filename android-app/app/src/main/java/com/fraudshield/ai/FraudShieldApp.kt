package com.fraudshield.ai

import android.app.Application
import com.fraudshield.ai.sync.SyncScheduler
import dagger.hilt.android.HiltAndroidApp

@HiltAndroidApp
class FraudShieldApp : Application() {
    override fun onCreate() {
        super.onCreate()
        runCatching { SyncScheduler.scheduleAll(this) }
    }
}
