package com.fraudshield.ai.service

class NotificationDeduplicator(private val maxEntries: Int = 1024) {
    private val processed = LinkedHashSet<String>()

    fun accept(key: String): Boolean {
        if (!processed.add(key)) return false
        if (processed.size > maxEntries) {
            val oldest = processed.iterator()
            oldest.next()
            oldest.remove()
        }
        return true
    }

    fun contains(key: String): Boolean = processed.contains(key)

    fun clear() = processed.clear()

    val size: Int get() = processed.size
}
