package com.ironsource.unity.androidbridge;

import org.cnrreforged.StubLog;

public class AndroidBridge {
    private static final AndroidBridge INSTANCE = new AndroidBridge();

    public static AndroidBridge getInstance() { return INSTANCE; }

    public void init(String appKey) { StubLog.call("AndroidBridge.init"); }
    public void init(String appKey, String[] adUnits) { StubLog.call("AndroidBridge.init"); }
    public void initISDemandOnly(String appKey, String[] adUnits) { StubLog.call("AndroidBridge.initISDemandOnly"); }
    public void reportAppStarted() { StubLog.call("AndroidBridge.reportAppStarted"); }
    public void onPause() { StubLog.call("AndroidBridge.onPause"); }
    public void onResume() { StubLog.call("AndroidBridge.onResume"); }
    public void setAge(int age) { StubLog.call("AndroidBridge.setAge"); }
    public void setGender(String g) { StubLog.call("AndroidBridge.setGender"); }
    public void setMediationSegment(String s) { StubLog.call("AndroidBridge.setMediationSegment"); }
    public String getAdvertiserId() { StubLog.call("AndroidBridge.getAdvertiserId"); return ""; }
    public void validateIntegration() { StubLog.call("AndroidBridge.validateIntegration"); }
    public void shouldTrackNetworkState(boolean b) { StubLog.call("AndroidBridge.shouldTrackNetworkState"); }
    public boolean setDynamicUserId(String id) { StubLog.call("AndroidBridge.setDynamicUserId"); return false; }
    public void setAdaptersDebug(boolean b) { StubLog.call("AndroidBridge.setAdaptersDebug"); }
    public void setUserId(String id) { StubLog.call("AndroidBridge.setUserId"); }
    public void showRewardedVideo() { StubLog.call("AndroidBridge.showRewardedVideo"); }
    public void showRewardedVideo(String p) { StubLog.call("AndroidBridge.showRewardedVideo"); }
    public boolean isRewardedVideoAvailable() { StubLog.call("AndroidBridge.isRewardedVideoAvailable"); return false; }
    public boolean isRewardedVideoPlacementCapped(String p) { StubLog.call("AndroidBridge.isRewardedVideoPlacementCapped"); return false; }
    public String getPlacementInfo(String p) { StubLog.call("AndroidBridge.getPlacementInfo"); return ""; }
    public void setRewardedVideoServerParams(String json) { StubLog.call("AndroidBridge.setRewardedVideoServerParams"); }
    public void clearRewardedVideoServerParams() { StubLog.call("AndroidBridge.clearRewardedVideoServerParams"); }
    public void showISDemandOnlyRewardedVideo(String i) { StubLog.call("AndroidBridge.showISDemandOnlyRewardedVideo"); }
    public void showISDemandOnlyRewardedVideo(String i, String p) { StubLog.call("AndroidBridge.showISDemandOnlyRewardedVideo"); }
    public boolean isISDemandOnlyRewardedVideoAvailable(String i) { StubLog.call("AndroidBridge.isISDemandOnlyRewardedVideoAvailable"); return false; }
    public void loadInterstitial() { StubLog.call("AndroidBridge.loadInterstitial"); }
    public void showInterstitial() { StubLog.call("AndroidBridge.showInterstitial"); }
    public void showInterstitial(String p) { StubLog.call("AndroidBridge.showInterstitial"); }
    public boolean isInterstitialReady() { StubLog.call("AndroidBridge.isInterstitialReady"); return false; }
    public boolean isInterstitialPlacementCapped(String p) { StubLog.call("AndroidBridge.isInterstitialPlacementCapped"); return false; }
    public void loadISDemandOnlyInterstitial(String i) { StubLog.call("AndroidBridge.loadISDemandOnlyInterstitial"); }
    public void showISDemandOnlyInterstitial(String i) { StubLog.call("AndroidBridge.showISDemandOnlyInterstitial"); }
    public void showISDemandOnlyInterstitial(String i, String p) { StubLog.call("AndroidBridge.showISDemandOnlyInterstitial"); }
    public boolean isISDemandOnlyInterstitialReady(String i) { StubLog.call("AndroidBridge.isISDemandOnlyInterstitialReady"); return false; }
    public void showOfferwall() { StubLog.call("AndroidBridge.showOfferwall"); }
    public void showOfferwall(String p) { StubLog.call("AndroidBridge.showOfferwall"); }
    public void getOfferwallCredits() { StubLog.call("AndroidBridge.getOfferwallCredits"); }
    public boolean isOfferwallAvailable() { StubLog.call("AndroidBridge.isOfferwallAvailable"); return false; }
    public void loadBanner(String description, int width, int height, int position) { StubLog.call("AndroidBridge.loadBanner"); }
    public void loadBanner(String description, int width, int height, int position, String p) { StubLog.call("AndroidBridge.loadBanner"); }
    public void loadBanner(int size, int position) { StubLog.call("AndroidBridge.loadBanner"); }
    public void loadBanner(int size, int position, String p) { StubLog.call("AndroidBridge.loadBanner"); }
    public void destroyBanner() { StubLog.call("AndroidBridge.destroyBanner"); }
    public void displayBanner() { StubLog.call("AndroidBridge.displayBanner"); }
    public void hideBanner() { StubLog.call("AndroidBridge.hideBanner"); }
    public boolean isBannerPlacementCapped(String p) { StubLog.call("AndroidBridge.isBannerPlacementCapped"); return false; }
    public void setConsent(boolean b) { StubLog.call("AndroidBridge.setConsent"); }
    public void setSegment(String json) { StubLog.call("AndroidBridge.setSegment"); }
    public void setPluginData(String a, String b, String c) { StubLog.call("AndroidBridge.setPluginData"); }
    public void setUnityAdsListener(Object o) { StubLog.call("AndroidBridge.setUnityAdsListener"); }
}
