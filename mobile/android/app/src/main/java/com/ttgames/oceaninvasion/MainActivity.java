package com.ttgames.oceaninvasion;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(LANPlugin.class);
        super.onCreate(savedInstanceState);
    }
}
