#!/bin/bash
# Installs the app on the running emulator and tests it.
mkdir -p test-out
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb install -r app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb shell pm grant io.github.blindryan.avutility android.permission.POST_NOTIFICATIONS
adb logcat -c
timeout 900 adb shell am instrument -w io.github.blindryan.avutility.test/androidx.test.runner.AndroidJUnitRunner | tee test-out/result.txt
adb logcat -d -s AVU AndroidRuntime | tail -80
adb pull /sdcard/Android/data/io.github.blindryan.avutility/files/screen.png test-out/ || true
adb shell 'ls -l "/sdcard/Download/AV Utility"'
grep -q "^OK (" test-out/result.txt
