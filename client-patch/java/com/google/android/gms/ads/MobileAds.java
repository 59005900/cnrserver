package com.google.android.gms.ads;

import org.cnrreforged.StubLog;

public class MobileAds {
    public static void initialize(Object context, String applicationId) { StubLog.call("MobileAds.initialize"); }
    public static void initialize(Object context) { StubLog.call("MobileAds.initialize"); }
    public static void initialize(Object context, Object listener) { StubLog.call("MobileAds.initialize"); }
    public static void setAppMuted(boolean muted) { StubLog.call("MobileAds.setAppMuted"); }
    public static void setAppVolume(float volume) { StubLog.call("MobileAds.setAppVolume"); }
    public static Object getInitializationStatus() { StubLog.call("MobileAds.getInitializationStatus"); return null; }
}
