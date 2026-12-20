package com.google.unity.ads;

import android.app.Activity;
import org.cnrreforged.StubLog;

public class NativeAdLoader {
    public NativeAdLoader(Activity activity, String adUnitId, UnityAdLoaderListener listener) { StubLog.call("NativeAdLoader.<init>"); }
    public void configureCustomNativeTemplateAd(String templateId, boolean usesCustomClickHandler) { StubLog.call("NativeAdLoader.configureCustomNativeTemplateAd"); }
    public void create() { StubLog.call("NativeAdLoader.create"); }
    public void loadAd(Object request) { StubLog.call("NativeAdLoader.loadAd"); }
}
