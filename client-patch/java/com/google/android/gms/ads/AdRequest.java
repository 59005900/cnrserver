package com.google.android.gms.ads;

import org.cnrreforged.StubLog;
import java.util.Date;
import java.util.HashSet;
import java.util.Set;

public class AdRequest {
    public static final int ERROR_CODE_INTERNAL_ERROR = 0;
    public static final int ERROR_CODE_INVALID_REQUEST = 1;
    public static final int ERROR_CODE_NETWORK_ERROR = 2;
    public static final int ERROR_CODE_NO_FILL = 3;
    public static final int GENDER_UNKNOWN = 0;
    public static final int GENDER_MALE = 1;
    public static final int GENDER_FEMALE = 2;
    public static final int MAX_CONTENT_URL_LENGTH = 512;

    public static class Builder {
        public Builder() { StubLog.call("AdRequest.Builder.<init>"); }
        public Builder addKeyword(String keyword) { StubLog.call("AdRequest.Builder.addKeyword"); return this; }
        public Builder addTestDevice(String deviceId) { StubLog.call("AdRequest.Builder.addTestDevice"); return this; }
        public Builder setBirthday(Date birthday) { StubLog.call("AdRequest.Builder.setBirthday"); return this; }
        public Builder setContentUrl(String contentUrl) { StubLog.call("AdRequest.Builder.setContentUrl"); return this; }
        public Builder setGender(int gender) { StubLog.call("AdRequest.Builder.setGender"); return this; }
        public Builder setLocation(Object location) { StubLog.call("AdRequest.Builder.setLocation"); return this; }
        public Builder setRequestAgent(String requestAgent) { StubLog.call("AdRequest.Builder.setRequestAgent"); return this; }
        public Builder tagForChildDirectedTreatment(boolean tagForChildDirectedTreatment) { StubLog.call("AdRequest.Builder.tagForChildDirectedTreatment"); return this; }
        public Builder addNetworkExtras(Object extras) { StubLog.call("AdRequest.Builder.addNetworkExtras"); return this; }
        public Builder addNetworkExtrasBundle(Class adapterClass, android.os.Bundle extras) { StubLog.call("AdRequest.Builder.addNetworkExtrasBundle"); return this; }
        public AdRequest build() { StubLog.call("AdRequest.Builder.build"); return new AdRequest(); }
    }

    public AdRequest() { StubLog.call("AdRequest.<init>"); }
}
