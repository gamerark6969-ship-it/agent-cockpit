package app.agentcockpit.studio;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.*;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.net.Uri;
import android.os.*;
import android.support.customtabs.ICustomTabsCallback;
import android.support.customtabs.ICustomTabsService;

public final class StudioActivity extends Activity {
    private static final String SERVICE = "android.support.customtabs.action.CustomTabsService";
    private static final Uri STUDIO = Uri.parse("https://agent-cockpit-pwa.onrender.com/studio");
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable fallback = () -> launch(null, null);
    private boolean bound;
    private boolean launched;

    // Chrome identifies the caller through this registered session when verifying the website.
    private final ICustomTabsCallback.Stub session = new ICustomTabsCallback.Stub() {
        public void onNavigationEvent(int event, Bundle extras) {}
        public void extraCallback(String name, Bundle args) {}
        public Bundle extraCallbackWithResult(String name, Bundle args) { return null; }
        public void onMessageChannelReady(Bundle extras) {}
        public void onPostMessage(String message, Bundle extras) {}
        public void onRelationshipValidationResult(int relation, Uri origin, boolean valid, Bundle extras) {}
        public void onActivityResized(int height, int width, Bundle extras) {}
    };
    private final ServiceConnection connection = new ServiceConnection() {
        public void onServiceConnected(ComponentName name, IBinder binder) {
            ICustomTabsService service = ICustomTabsService.Stub.asInterface(binder);
            try {
                service.warmup(0);
                if (service.newSession(session)) {
                    launch(name.getPackageName(), session);
                    return;
                }
            } catch (RemoteException disconnected) {
                // A browser can disappear between binding and opening Studio.
            }
            fallback.run();
        }
        public void onServiceDisconnected(ComponentName name) { fallback.run(); }
    };

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        ResolveInfo browser = getPackageManager().resolveActivity(viewIntent(), PackageManager.MATCH_DEFAULT_ONLY);
        if (browser != null) {
            Intent service = new Intent(SERVICE).setPackage(browser.activityInfo.packageName);
            bound = bindService(service, connection, BIND_AUTO_CREATE);
        }
        if (bound) handler.postDelayed(fallback, 3500);
        else fallback.run();
    }

    private Intent viewIntent() {
        return new Intent(Intent.ACTION_VIEW, STUDIO).addCategory(Intent.CATEGORY_BROWSABLE);
    }

    private void launch(String browserPackage, IBinder sessionToken) {
        if (launched || isDestroyed()) return;
        launched = true;
        handler.removeCallbacks(fallback);
        Intent browser = viewIntent().setPackage(browserPackage);
        Bundle extras = new Bundle();
        extras.putBinder("android.support.customtabs.extra.SESSION", sessionToken);
        extras.putInt("android.support.customtabs.extra.TOOLBAR_COLOR", 0xff0a0a0a);
        extras.putBoolean("android.support.customtabs.extra.LAUNCH_AS_TRUSTED_WEB_ACTIVITY", sessionToken != null);
        browser.putExtras(extras);
        try {
            startActivity(browser);
            finish();
        } catch (ActivityNotFoundException missingBrowser) {
            new AlertDialog.Builder(this)
                .setMessage("Install or enable a browser to open Agent Cockpit.")
                .setPositiveButton(android.R.string.ok, (dialog, which) -> finish())
                .setOnCancelListener(dialog -> finish())
                .show();
        }
    }
    @Override
    protected void onDestroy() {
        handler.removeCallbacks(fallback);
        if (bound) unbindService(connection);
        super.onDestroy();
    }
}
