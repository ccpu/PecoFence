//! Fork policy: these restrictions are enforced independently of saved preferences.
//! Keep this file separate from upstream code so ordinary upstream merges retain it.

use crate::Settings;

pub const MESSAGE: &str = "Offline privacy build: networking, WebView2, plugins and background scripts are disabled. Use pecofence-cli or config.json to change settings.";

pub fn network_allowed() -> bool {
    false
}

pub fn usage_allowed() -> bool {
    false
}

pub fn webview_allowed() -> bool {
    false
}

pub fn background_code_allowed() -> bool {
    false
}

/// Must be called before URL resolution, proxy discovery or opening a connection.
pub fn require_network() -> Result<(), String> {
    if network_allowed() {
        Ok(())
    } else {
        Err(MESSAGE.into())
    }
}

/// Old configurations, imports and CLI changes cannot enable online services.
pub fn constrain_settings(settings: &mut Settings) {
    settings.usage_stats = false;
    settings.auto_check_updates = false;
    settings.tools.allow_system = false;
}

#[cfg(test)]
mod tests {
    use super::*;

    fn online_settings() -> Settings {
        Settings {
            usage_stats: true,
            auto_check_updates: true,
            tools: crate::ToolSettings {
                allow_system: true,
                ..Default::default()
            },
            ..Default::default()
        }
    }

    #[test]
    fn offline_policy_cannot_be_enabled_by_preferences() {
        let mut settings = online_settings();
        constrain_settings(&mut settings);
        assert!(!settings.usage_stats);
        assert!(!settings.auto_check_updates);
        assert!(!settings.tools.allow_system);
        assert!(!network_allowed());
        assert!(!usage_allowed());
        assert!(!webview_allowed());
        assert!(!background_code_allowed());
        assert_eq!(require_network(), Err(MESSAGE.into()));
    }

    #[test]
    fn fresh_and_partial_settings_do_not_enable_online_services() {
        let mut saved = serde_json::to_value(Settings::default()).unwrap();
        saved.as_object_mut().unwrap().remove("usageStats");
        saved.as_object_mut().unwrap().remove("autoCheckUpdates");
        for settings in [
            Settings::default(),
            serde_json::from_value::<Settings>(saved).unwrap(),
        ] {
            assert!(!settings.usage_stats);
            assert!(!settings.auto_check_updates);
            assert!(!settings.tools.allow_system);
        }
    }

    #[test]
    fn loading_an_upstream_config_forces_online_preferences_off() {
        let config = crate::Config {
            settings: online_settings(),
            ..Default::default()
        };
        let loaded = crate::LoadOutcome::Primary(config).into_config();
        assert!(!loaded.settings.usage_stats);
        assert!(!loaded.settings.auto_check_updates);
        assert!(!loaded.settings.tools.allow_system);
    }
}
