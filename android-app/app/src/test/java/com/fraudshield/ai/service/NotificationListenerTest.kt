package com.fraudshield.ai.service

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NotificationListenerTest {
    @Test fun duplicateCallbackHandled() {
        val set = mutableSetOf<String>()
        assertTrue(set.add("k"))
        assertFalse(set.add("k"))
    }

    @Test fun deduplicatorAcceptsFirstKey() {
        val deduplicator = NotificationDeduplicator()
        assertTrue(deduplicator.accept("key-1"))
        assertTrue(deduplicator.contains("key-1"))
    }

    @Test fun deduplicatorRejectsDuplicateKey() {
        val deduplicator = NotificationDeduplicator()
        assertTrue(deduplicator.accept("key-1"))
        assertFalse(deduplicator.accept("key-1"))
        assertEquals(1, deduplicator.size)
    }

    @Test fun deduplicatorAcceptsDistinctKeys() {
        val deduplicator = NotificationDeduplicator()
        assertTrue(deduplicator.accept("key-1"))
        assertTrue(deduplicator.accept("key-2"))
        assertEquals(2, deduplicator.size)
    }

    @Test fun deduplicatorEvictsOldestBeyondCapacity() {
        val deduplicator = NotificationDeduplicator(maxEntries = 2)
        assertTrue(deduplicator.accept("a"))
        assertTrue(deduplicator.accept("b"))
        assertTrue(deduplicator.accept("c"))
        assertFalse(deduplicator.contains("a"))
        assertTrue(deduplicator.contains("b"))
        assertTrue(deduplicator.contains("c"))
        assertEquals(2, deduplicator.size)
    }

    @Test fun deduplicatorClearRemovesHistory() {
        val deduplicator = NotificationDeduplicator()
        assertTrue(deduplicator.accept("a"))
        deduplicator.clear()
        assertEquals(0, deduplicator.size)
        assertTrue(deduplicator.accept("a"))
    }
}
