package com.fraudshield.ai.service

import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification

class FraudShieldNotificationListenerService : NotificationListenerService() {
    private val processed = NotificationDeduplicator()
    override fun onNotificationPosted(sbn: StatusBarNotification?) {
        val key = sbn?.key ?: return
        if (!processed.accept(key)) return // duplicate callback handling
        val text = sbn.notification?.extras?.getString("android.text") ?: ""
        // allowlist/blocklist simple
    }
}