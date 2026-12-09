plugins {
    id("com.android.application") version "8.7.3" apply false
    // Kotlin 2.0.21 的 JavaVersion.parse 不认 Java 25（JBR）——2.1.20+ 修复
    id("org.jetbrains.kotlin.android") version "2.1.20" apply false
}
