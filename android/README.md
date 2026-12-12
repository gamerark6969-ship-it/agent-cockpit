# Agent Cockpit for Android

Install `out/Agent-Cockpit.apk` on Android 7 or later and tap **Agent Cockpit**. The launcher opens Studio as a full-screen Trusted Web Activity after the browser verifies the deployed Digital Asset Links association. Until verification succeeds, a Custom Tab displays the site address. Both modes use your browser profile. A browser without Custom Tabs opens a regular tab. Sign in to Studio and connect Google from that browser. Internet access and the hosted Studio service are required.

## Build on Windows

Install JDK 17, Android SDK Platform 34 and Build Tools 34.0.0. Set `ANDROID_HOME` to the SDK path. Use the same private PKCS12 keystore with alias `studio` for every release. Provide its password through `COCKPIT_SIGNING_PASSWORD`, then run:

```powershell
./android/Build.ps1 -KeyStore C:/private/studio.p12
```

The build verifies the signature before writing the APK to `android/out`. The personal signing key on the build PC lives under `%LOCALAPPDATA%/AgentCockpit/signing`. Its password file is encrypted with Windows DPAPI for the current account. Keep a secure backup of the key and password for future updates.
