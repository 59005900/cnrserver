package com.google.unity.ads;

import android.app.Activity;
import org.cnrreforged.StubLog;

public class PluginUtils {
    public static float getDensity(Activity activity) { StubLog.call("PluginUtils.getDensity"); return 1.0f; }
    public static boolean isInitialized() { StubLog.call("PluginUtils.isInitialized"); return true; }
    public static Activity getUnityActivity() { StubLog.call("PluginUtils.getUnityActivity"); return null; }
    public static Object getClass() { StubLog.call("PluginUtils.getClass"); return PluginUtils.class; }
}
