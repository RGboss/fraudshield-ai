package com.fraudshield.ai.domain.extractor

object CategoryClassifier {
    private val categoryKeywords: List<Pair<String, List<String>>> = listOf(
        "Food" to listOf(
            "swiggy", "zomato", "restaurant", "cafe", "coffee", "food",
            "dominos", "pizza", "grocery", "groceries", "blinkit", "zepto",
        ),
        "Transport" to listOf(
            "uber", "ola", "metro", "fuel", "petrol", "diesel", "irctc",
            "railway", "flight", "airline", "parking", "fastag",
        ),
        "Shopping" to listOf(
            "amazon", "flipkart", "myntra", "ajio", "shopping", "mall",
            "store", "retail", "meesho",
        ),
        "Utilities" to listOf(
            "electricity", "water", "bill", "recharge", "broadband", "jio",
            "airtel", "vodafone", "gas", "utility",
        ),
        "Entertainment" to listOf(
            "netflix", "spotify", "prime", "hotstar", "youtube", "bookmyshow",
            "cinema", "entertainment",
        ),
        "Health" to listOf(
            "pharmacy", "hospital", "clinic", "medical", "apollo", "health", "doctor",
        ),
        "Income" to listOf(
            "salary", "payroll", "interest", "dividend", "refund", "reversal", "cashback",
        ),
    )

    fun classify(
        merchant: String?,
        description: String? = null,
        direction: String = "debit",
    ): String {
        val haystack = listOfNotNull(merchant, description)
            .joinToString(" ")
            .lowercase()
        categoryKeywords.forEach { (category, keywords) ->
            if (keywords.any { haystack.contains(it) }) return category
        }
        if (direction.equals("credit", ignoreCase = true)) return "Income"
        return "Other"
    }
}
