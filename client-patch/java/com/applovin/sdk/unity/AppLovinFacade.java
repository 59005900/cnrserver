package com.applovin.sdk.unity;

import org.cnrreforged.StubLog;

public final class AppLovinFacade {
    private AppLovinFacade() {}

    public static void InitializeSdk(android.app.Activity a) { StubLog.call("AppLovinFacade.InitializeSdk"); }
    public static void SetSdkKey(android.app.Activity a, String k) { StubLog.call("AppLovinFacade.SetSdkKey"); }
    public static void ShowAd(android.app.Activity a, String x, String y) { StubLog.call("AppLovinFacade.ShowAd"); }
    public static void ShowAd(android.app.Activity a, String zone) { StubLog.call("AppLovinFacade.ShowAd"); }
    public static void HideAd(android.app.Activity a) { StubLog.call("AppLovinFacade.HideAd"); }
    public static void SetAdPosition(android.app.Activity a, String x, String y) { StubLog.call("AppLovinFacade.SetAdPosition"); }
    public static void SetAdWidth(android.app.Activity a, String w) { StubLog.call("AppLovinFacade.SetAdWidth"); }
    public static void ShowInterstitial(android.app.Activity a) { StubLog.call("AppLovinFacade.ShowInterstitial"); }
    public static void ShowInterstitial(android.app.Activity a, String p) { StubLog.call("AppLovinFacade.ShowInterstitial"); }
    public static void ShowInterstitialForZoneId(android.app.Activity a, String z) { StubLog.call("AppLovinFacade.ShowInterstitialForZoneId"); }
    public static void LoadIncentInterstitial(android.app.Activity a) { StubLog.call("AppLovinFacade.LoadIncentInterstitial"); }
    public static void LoadIncentInterstitial(android.app.Activity a, String z) { StubLog.call("AppLovinFacade.LoadIncentInterstitial"); }
    public static void ShowIncentInterstitial(android.app.Activity a) { StubLog.call("AppLovinFacade.ShowIncentInterstitial"); }
    public static void ShowIncentInterstitial(android.app.Activity a, String p) { StubLog.call("AppLovinFacade.ShowIncentInterstitial"); }
    public static void ShowIncentInterstitialForZoneId(android.app.Activity a, String z) { StubLog.call("AppLovinFacade.ShowIncentInterstitialForZoneId"); }
    public static boolean IsIncentReady(android.app.Activity a) { StubLog.call("AppLovinFacade.IsIncentReady"); return false; }
    public static boolean IsIncentReady(android.app.Activity a, String z) { StubLog.call("AppLovinFacade.IsIncentReady"); return false; }
    public static void PreloadInterstitial(android.app.Activity a) { StubLog.call("AppLovinFacade.PreloadInterstitial"); }
    public static void PreloadInterstitial(android.app.Activity a, String z) { StubLog.call("AppLovinFacade.PreloadInterstitial"); }
    public static String IsInterstitialReady(android.app.Activity a) { StubLog.call("AppLovinFacade.IsInterstitialReady"); return ""; }
    public static String IsInterstitialReady(android.app.Activity a, String z) { StubLog.call("AppLovinFacade.IsInterstitialReady"); return ""; }
    public static String IsInterstitialShowing(android.app.Activity a) { StubLog.call("AppLovinFacade.IsInterstitialShowing"); return ""; }
    public static void SetVerboseLoggingOn(String b) { StubLog.call("AppLovinFacade.SetVerboseLoggingOn"); }
    public static void SetMuted(String b) { StubLog.call("AppLovinFacade.SetMuted"); }
    public static boolean IsMuted() { StubLog.call("AppLovinFacade.IsMuted"); return false; }
    public static void SetTestAdsEnabled(String b) { StubLog.call("AppLovinFacade.SetTestAdsEnabled"); }
    public static boolean IsTestAdsEnabled() { StubLog.call("AppLovinFacade.IsTestAdsEnabled"); return false; }
    public static void SetUnityAdListener(String go) { StubLog.call("AppLovinFacade.SetUnityAdListener"); }
    public static void SetUnityAdListener(android.app.Activity a, String go) { StubLog.call("AppLovinFacade.SetUnityAdListener"); }
    public static void SetRewardedVideoUsername(android.app.Activity a, String u) { StubLog.call("AppLovinFacade.SetRewardedVideoUsername"); }
    public static void SetHasUserConsent(String b) { StubLog.call("AppLovinFacade.SetHasUserConsent"); }
    public static boolean HasUserConsent() { StubLog.call("AppLovinFacade.HasUserConsent"); return false; }
    public static void SetIsAgeRestrictedUser(String b) { StubLog.call("AppLovinFacade.SetIsAgeRestrictedUser"); }
    public static boolean IsAgeRestrictedUser() { StubLog.call("AppLovinFacade.IsAgeRestrictedUser"); return false; }
    public static void EnableImmersiveMode(android.app.Activity a) { StubLog.call("AppLovinFacade.EnableImmersiveMode"); }
    public static boolean IsPreloadedInterstitialVideo(android.app.Activity a) { StubLog.call("AppLovinFacade.IsPreloadedInterstitialVideo"); return false; }
}
