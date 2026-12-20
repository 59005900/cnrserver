package com.vasilij.unbiasedtime;

import android.content.Context;
import org.cnrreforged.StubLog;

// Use the device clock in place of the network time service.
public final class UnbiasedTime {
    private UnbiasedTime() {}

    public static void vtcOnSessionStart(Context context) {
        StubLog.call("UnbiasedTime.vtcOnSessionStart");
    }

    public static void vtcOnSessionEnd(Context context) {
        StubLog.call("UnbiasedTime.vtcOnSessionEnd");
    }

    public static long vtcTimestampOffset(Context context) {
        return 0L;
    }

    public static long vtcTimestampOffset() {
        return 0L;
    }

    public static boolean vtcUsingDeviceTime(Context context) {
        return true;
    }

    public static boolean vtcUsingDeviceTime() {
        return true;
    }
}
