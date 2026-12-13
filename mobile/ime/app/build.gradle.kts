plugins {
    // AGP 9 内置 Kotlin 支持；再应用 org.jetbrains.kotlin.android 会撞名
    id("com.android.application")
}

android {
    namespace = "com.uniability.typability"
    compileSdk = 37

    defaultConfig {
        applicationId = "com.uniability.typability"
        minSdk = 26
        targetSdk = 37
        versionCode = 1
        versionName = "0.1.0"
        // 与 fork 趟通的参数一致：静态 STL，rime-static 里有 C++ 异常/RTTI
        externalNativeBuild {
            cmake {
                arguments("-DANDROID_STL=c++_static")
                abiFilters += listOf("arm64-v8a")
            }
        }
    }

    externalNativeBuild {
        cmake {
            version = "4.1.2"
            path = file("src/main/jni/CMakeLists.txt")
        }
    }

    buildTypes {
        debug {
            applicationIdSuffix = ".debug"
        }
        release {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    packaging {
        jniLibs {
            useLegacyPackaging = true
        }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.17.0")
    implementation("androidx.appcompat:appcompat:1.7.1")
}
