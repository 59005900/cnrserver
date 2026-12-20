package com.google.unity.ads;

import android.app.Activity;
import org.cnrreforged.StubLog;

public class Interstitial {
    public Interstitial(Activity activity, UnityAdListener listener) { StubLog.call("Interstitial.<init>"); }
    public void create(String adUnitId) { StubLog.call("Interstitial.create"); }
    public void loadAd(Object request) { StubLog.call("Interstitial.loadAd"); }
    public boolean isLoaded() { StubLog.call("Interstitial.isLoaded"); return false; }
    public void show() { StubLog.call("Interstitial.show"); }
    public void destroy() { StubLog.call("Interstitial.destroy"); }
    public String getMediationAdapterClassName() { StubLog.call("Interstitial.getMediationAdapterClassName"); return ""; }
}
