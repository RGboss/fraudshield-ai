package com.fraudshield.ai.data

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import com.fraudshield.ai.data.db.FraudShieldDatabase
import com.fraudshield.ai.data.db.ReconciliationGroupEntity
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.ConscryptMode
import org.robolectric.annotation.SQLiteMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@ConscryptMode(ConscryptMode.Mode.OFF)
@SQLiteMode(SQLiteMode.Mode.LEGACY)
class NotificationRepositoryTest {
    private lateinit var db: FraudShieldDatabase
    private lateinit var repository: NotificationRepository

    @Before
    fun setUp() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        db = Room.inMemoryDatabaseBuilder(context, FraudShieldDatabase::class.java)
            .allowMainThreadQueries()
            .build()
        repository = NotificationRepository(db)
    }

    @After
    fun tearDown() {
        db.close()
    }

    @Test
    fun ingestStoresRedactedNotification() = runBlocking {
        val result = repository.ingestNotification(
            id = "n1",
            sourcePackage = "com.bank",
            rawText = "Your OTP is 123456 for Rs. 500",
            receivedAt = 100L,
        )
        assertEquals("[REDACTED]", result.notification.redactedText)
        assertEquals("[REDACTED]", db.sanitizedNotificationDao().getById("n1")!!.redactedText)
    }

    @Test
    fun ingestStoresExtractedTransaction() = runBlocking {
        val result = repository.ingestNotification(
            id = "n2",
            sourcePackage = "com.bank",
            rawText = "Paid Rs. 1,234.50 to merchant",
            receivedAt = 100L,
        )
        assertNotNull(result.transaction)
        assertEquals(123450L, result.transaction!!.amountPaise)
        assertEquals("COMPLETED", result.transaction!!.lifecycle)
        assertEquals(1, db.transactionDao().count())
    }

    @Test
    fun ingestWithoutAmountStoresOnlyNotification() = runBlocking {
        val result = repository.ingestNotification("n3", "com.chat", "Hello there", 100L)
        assertNull(result.transaction)
        assertEquals(1, db.sanitizedNotificationDao().count())
        assertEquals(0, db.transactionDao().count())
    }

    @Test
    fun ingestFailedPaymentUsesFailedLifecycle() = runBlocking {
        val result = repository.ingestNotification("n4", "com.bank", "Rs. 100 failed", 100L)
        assertEquals("FAILED", result.transaction!!.lifecycle)
        assertEquals("FAILED", result.transaction!!.status)
    }

    @Test
    fun ingestPendingPaymentUsesPendingLifecycle() = runBlocking {
        val result = repository.ingestNotification("n5", "com.bank", "Rs. 100 pending", 100L)
        assertEquals("PENDING", result.transaction!!.lifecycle)
    }

    @Test
    fun ingestLargeAmountSetsAnomalyStatus() = runBlocking {
        val result = repository.ingestNotification("n6", "com.bank", "Rs. 60,000 paid", 100L)
        assertTrue(result.transaction!!.anomalyStatus.contains("LARGE_AMOUNT"))
    }

    @Test
    fun ingestIsIdempotentForSameSourceRecord() = runBlocking {
        repository.ingestNotification("same", "com.bank", "Rs. 10 paid", 100L)
        repository.ingestNotification("same", "com.bank", "Rs. 10 paid", 200L)
        assertEquals(1, db.sanitizedNotificationDao().count())
        assertEquals(1, db.transactionDao().count())
    }

    @Test
    fun deleteNotificationRemovesOnlyTarget() = runBlocking {
        repository.ingestNotification("a", "com.bank", "Hello", 100L)
        repository.ingestNotification("b", "com.bank", "Hello", 100L)
        assertTrue(repository.deleteNotification("a"))
        assertFalse(repository.deleteNotification("missing"))
        assertNull(db.sanitizedNotificationDao().getById("a"))
        assertNotNull(db.sanitizedNotificationDao().getById("b"))
    }

    @Test
    fun deleteTransactionRemovesOnlyTarget() = runBlocking {
        repository.ingestNotification("a", "com.bank", "Rs. 10 paid", 100L)
        repository.ingestNotification("b", "com.bank", "Rs. 20 paid", 100L)
        assertTrue(repository.deleteTransaction("txn_a"))
        assertFalse(repository.deleteTransaction("txn_missing"))
        assertNull(db.transactionDao().getById("txn_a"))
        assertNotNull(db.transactionDao().getById("txn_b"))
    }

    @Test
    fun deleteTransactionsByLifecycle() = runBlocking {
        repository.ingestNotification("a", "com.bank", "Rs. 10 failed", 100L)
        repository.ingestNotification("b", "com.bank", "Rs. 20 failed", 100L)
        repository.ingestNotification("c", "com.bank", "Rs. 30 paid", 100L)
        assertEquals(2, repository.deleteTransactionsByLifecycle("FAILED"))
        assertEquals(1, db.transactionDao().count())
    }

    @Test
    fun purgeNotificationsBeforeCutoffKeepsRecent() = runBlocking {
        repository.ingestNotification("old", "com.bank", "Hello", 100L)
        repository.ingestNotification("new", "com.bank", "Hello", 300L)
        assertEquals(1, repository.purgeNotificationsBefore(200L))
        assertNull(db.sanitizedNotificationDao().getById("old"))
        assertNotNull(db.sanitizedNotificationDao().getById("new"))
    }

    @Test
    fun deleteAllUserDataClearsEveryTable() = runBlocking {
        repository.ingestNotification("a", "com.bank", "Rs. 10 paid", 100L)
        db.reconciliationGroupDao().insert(ReconciliationGroupEntity("g1", 1, 1000L))
        val deleted = repository.deleteAllUserData()
        assertEquals(3, deleted)
        assertEquals(0, db.sanitizedNotificationDao().count())
        assertEquals(0, db.transactionDao().count())
        assertEquals(0, db.reconciliationGroupDao().count())
    }
}
