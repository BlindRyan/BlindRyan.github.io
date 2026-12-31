plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

val appVersion = "1.3"
val runNumber = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()

android {
    namespace = "io.github.blindryan.avutility"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.github.blindryan.avutility"
        minSdk = 29
        targetSdk = 34
        versionCode = runNumber
        versionName = "$appVersion build $runNumber"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        // Phones use arm64. The automatic test runs on an x86_64 emulator.
        ndk { abiFilters += (findProperty("abi") as String? ?: "arm64-v8a") }
    }

    signingConfigs {
        // Fixed, public test key so each new test build installs over the last one.
        getByName("debug") {
            storeFile = file("test-signing.keystore")
            storePassword = "android"
            keyAlias = "androiddebugkey"
            keyPassword = "android"
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("debug")
        }
    }
    // Python and FFmpeg are run as programs, so they must be unpacked on install.
    packaging { jniLibs { useLegacyPackaging = true } }
    buildFeatures { buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    val ytdl = "0.18.1"
    implementation("io.github.junkfood02.youtubedl-android:library:$ytdl")
    implementation("io.github.junkfood02.youtubedl-android:ffmpeg:$ytdl")
    androidTestImplementation("androidx.test:runner:1.6.2")
    androidTestImplementation("androidx.test:core:1.6.1")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
}
