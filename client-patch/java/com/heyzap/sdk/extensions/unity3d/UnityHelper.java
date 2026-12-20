package com.heyzap.sdk.extensions.unity3d;

import org.cnrreforged.StubLog;

public final class UnityHelper {
    private UnityHelper() {}

    public static void start(String publisherId, int options) { StubLog.call("UnityHelper.start"); }
    public static void start(String publisherId, int options, String gameObject) { StubLog.call("UnityHelper.start"); }
    public static void showBanner(String tag, String position) { StubLog.call("UnityHelper.showBanner"); }
    public static String getBannerDimensions() { StubLog.call("UnityHelper.getBannerDimensions"); return ""; }
    public static void hideBanner() { StubLog.call("UnityHelper.hideBanner"); }
    public static void destroyBanner() { StubLog.call("UnityHelper.destroyBanner"); }
    public static void setUserGender(String g) { StubLog.call("UnityHelper.setUserGender"); }
    public static void setUserLocation(double lat, double lon, double hAcc, double vAcc, double alt, long ts) { StubLog.call("UnityHelper.setUserLocation"); }
    public static void setUserLocation(float lat, float lon, float hAcc, float vAcc, float alt, long ts) { StubLog.call("UnityHelper.setUserLocation"); }
    public static void setUserPostalCode(String s) { StubLog.call("UnityHelper.setUserPostalCode"); }
    public static void setUserHouseholdIncome(int i) { StubLog.call("UnityHelper.setUserHouseholdIncome"); }
    public static void setUserMaritalStatus(String s) { StubLog.call("UnityHelper.setUserMaritalStatus"); }
    public static void setUserEducationLevel(String s) { StubLog.call("UnityHelper.setUserEducationLevel"); }
    public static void setUserBirthDate(String s) { StubLog.call("UnityHelper.setUserBirthDate"); }
    public static void fetchIncentivized(String tag) { StubLog.call("UnityHelper.fetchIncentivized"); }
    public static void showIncentivized(String tag) { StubLog.call("UnityHelper.showIncentivized"); }
    public static boolean isIncentivizedAvailable(String tag) { StubLog.call("UnityHelper.isIncentivizedAvailable"); return false; }
    public static void showInterstitial(String tag) { StubLog.call("UnityHelper.showInterstitial"); }
    public static void fetchInterstitial(String tag) { StubLog.call("UnityHelper.fetchInterstitial"); }
    public static boolean isInterstitialAvailable(String tag) { StubLog.call("UnityHelper.isInterstitialAvailable"); return false; }
    public static void chartboostLocationFetch(String l) { StubLog.call("UnityHelper.chartboostLocationFetch"); }
    public static boolean chartboostLocationIsAvailable(String l) { StubLog.call("UnityHelper.chartboostLocationIsAvailable"); return false; }
    public static void chartboostLocationShow(String l) { StubLog.call("UnityHelper.chartboostLocationShow"); }
    public static void showOfferWall(String tag) { StubLog.call("UnityHelper.showOfferWall"); }
    public static void showOfferWall(String tag, boolean a, boolean b) { StubLog.call("UnityHelper.showOfferWall"); }
    public static void fetchOfferWall(String tag) { StubLog.call("UnityHelper.fetchOfferWall"); }
    public static boolean isOfferWallAvailable(String tag) { StubLog.call("UnityHelper.isOfferWallAvailable"); return false; }
    public static void virtualCurrencyRequest(String currencyId) { StubLog.call("UnityHelper.virtualCurrencyRequest"); }
    public static void showVideo(String tag) { StubLog.call("UnityHelper.showVideo"); }
    public static void fetchVideo(String tag) { StubLog.call("UnityHelper.fetchVideo"); }
    public static boolean isVideoAvailable(String tag) { StubLog.call("UnityHelper.isVideoAvailable"); return false; }
    public static String getCustomPublisherData() { StubLog.call("UnityHelper.getCustomPublisherData"); return "{}"; }
    public static void setGdprConsent(boolean b) { StubLog.call("UnityHelper.setGdprConsent"); }
    public static void setGdprConsentData(String json) { StubLog.call("UnityHelper.setGdprConsentData"); }
    public static void clearGdprConsentData() { StubLog.call("UnityHelper.clearGdprConsentData"); }
    public static void showNetworkActivity() { StubLog.call("UnityHelper.showNetworkActivity"); }
    public static boolean onBackPressed() { StubLog.call("UnityHelper.onBackPressed"); return false; }
    public static boolean isNetworkInitialized(String network) { StubLog.call("UnityHelper.isNetworkInitialized"); return false; }
    public static void pauseExpensiveWork() { StubLog.call("UnityHelper.pauseExpensiveWork"); }
    public static void resumeExpensiveWork() { StubLog.call("UnityHelper.resumeExpensiveWork"); }
    public static void showDebugLogs() { StubLog.call("UnityHelper.showDebugLogs"); }
    public static void hideDebugLogs() { StubLog.call("UnityHelper.hideDebugLogs"); }
}
