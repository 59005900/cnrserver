package com.facebook.unity;

import com.unity3d.player.UnityPlayer;
import org.cnrreforged.StubLog;

// Report initialization without opening a Facebook session.
public final class FB {
    private FB() {}

    public static void Init(String params) {
        StubLog.call("FB.Init", params);
        UnityPlayer.UnitySendMessage("UnityFacebookSDKPlugin", "OnInitComplete", "{\"key_hash\":\"\"}");
    }
    public static void SetUserAgentSuffix(String params) { StubLog.call("FB.SetUserAgentSuffix", params); }
    public static void SetUserAgentSuffix() { StubLog.call("FB.SetUserAgentSuffix"); }
    public static void LoginWithReadPermissions(String params) { StubLog.call("FB.LoginWithReadPermissions", params); }
    public static void LoginWithReadPermissions() { StubLog.call("FB.LoginWithReadPermissions"); }
    public static void LoginWithPublishPermissions(String params) { StubLog.call("FB.LoginWithPublishPermissions", params); }
    public static void LoginWithPublishPermissions() { StubLog.call("FB.LoginWithPublishPermissions"); }
    public static void Logout(String params) { StubLog.call("FB.Logout", params); }
    public static void Logout() { StubLog.call("FB.Logout"); }
    public static void AppRequest(String params) { StubLog.call("FB.AppRequest", params); }
    public static void AppRequest() { StubLog.call("FB.AppRequest"); }
    public static void GameGroupCreate(String params) { StubLog.call("FB.GameGroupCreate", params); }
    public static void GameGroupCreate() { StubLog.call("FB.GameGroupCreate"); }
    public static void GameGroupJoin(String params) { StubLog.call("FB.GameGroupJoin", params); }
    public static void GameGroupJoin() { StubLog.call("FB.GameGroupJoin"); }
    public static void ShareLink(String params) { StubLog.call("FB.ShareLink", params); }
    public static void ShareLink() { StubLog.call("FB.ShareLink"); }
    public static void FeedShare(String params) { StubLog.call("FB.FeedShare", params); }
    public static void FeedShare() { StubLog.call("FB.FeedShare"); }
    public static void AppInvite(String params) { StubLog.call("FB.AppInvite", params); }
    public static void AppInvite() { StubLog.call("FB.AppInvite"); }
    public static void GetAppLink(String params) { StubLog.call("FB.GetAppLink", params); }
    public static void GetAppLink() { StubLog.call("FB.GetAppLink"); }
    public static void FetchDeferredAppLinkData(String params) { StubLog.call("FB.FetchDeferredAppLinkData", params); }
    public static void FetchDeferredAppLinkData() { StubLog.call("FB.FetchDeferredAppLinkData"); }
    public static void LogAppEvent(String params) { StubLog.call("FB.LogAppEvent", params); }
    public static void LogAppEvent() { StubLog.call("FB.LogAppEvent"); }
    public static void SetLimitEventUsage(String params) { StubLog.call("FB.SetLimitEventUsage", params); }
    public static void SetLimitEventUsage() { StubLog.call("FB.SetLimitEventUsage"); }
    public static void SetShareDialogMode(String params) { StubLog.call("FB.SetShareDialogMode", params); }
    public static void SetShareDialogMode() { StubLog.call("FB.SetShareDialogMode"); }
    public static void ActivateApp(String params) { StubLog.call("FB.ActivateApp", params); }
    public static void ActivateApp() { StubLog.call("FB.ActivateApp"); }
    public static void RefreshCurrentAccessToken(String params) { StubLog.call("FB.RefreshCurrentAccessToken", params); }
    public static void RefreshCurrentAccessToken() { StubLog.call("FB.RefreshCurrentAccessToken"); }
    public static void SetAutoLogAppEventsEnabled(String params) { StubLog.call("FB.SetAutoLogAppEventsEnabled", params); }
    public static void SetAutoLogAppEventsEnabled() { StubLog.call("FB.SetAutoLogAppEventsEnabled"); }
    public static void SetAdvertiserIDCollectionEnabled(String params) { StubLog.call("FB.SetAdvertiserIDCollectionEnabled", params); }
    public static void SetAdvertiserIDCollectionEnabled() { StubLog.call("FB.SetAdvertiserIDCollectionEnabled"); }
    public static String GetSdkVersion() { return "7.9.0-stub"; }
    public static boolean IsImplicitPurchaseLoggingEnabled() { return false; }
}
