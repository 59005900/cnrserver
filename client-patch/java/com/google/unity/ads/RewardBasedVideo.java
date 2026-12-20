package com.google.unity.ads;

import android.app.Activity;
import org.cnrreforged.StubLog;

public class RewardBasedVideo {
    public RewardBasedVideo(Activity activity, UnityRewardBasedVideoAdListener listener) { StubLog.call("RewardBasedVideo.<init>"); }
    public void create() { StubLog.call("RewardBasedVideo.create"); }
    public void loadAd(Object request, String adUnitId) { StubLog.call("RewardBasedVideo.loadAd"); }
    public boolean isLoaded() { StubLog.call("RewardBasedVideo.isLoaded"); return false; }
    public void show() { StubLog.call("RewardBasedVideo.show"); }
    public void destroy() { StubLog.call("RewardBasedVideo.destroy"); }
    public void setUserId(String userId) { StubLog.call("RewardBasedVideo.setUserId"); }
    public String getMediationAdapterClassName() { StubLog.call("RewardBasedVideo.getMediationAdapterClassName"); return ""; }
}
