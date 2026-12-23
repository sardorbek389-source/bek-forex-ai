from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    telegram_bot_token: str = ""
    twelvedata_api_key: str = ""
    default_symbol: str = "XAU/USD"
    signal_timeframes: str = "1min,5min,15min,1h,4h"
    min_signal_confidence: int = 80
    scan_cooldown_seconds: int = 30
    database_path: str = "data/bek_forex.sqlite3"
    mini_app_url: str = ""
    mt5_bridge_url: str = ""
    mt5_bridge_token: str = ""
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""
    signal_sms_to: str = ""
    openai_api_key: str = ""
    openai_model: str = "gpt-6.3-astra"
    openai_reasoning_effort: str = "high"
    nvidia_api_key: str = ""
    nvidia_model: str = "meta/llama-3.3-70b-instruct"
    eskiz_email: str = ""
    eskiz_password: str = ""
    eskiz_from: str = "4546"

    @property
    def timeframes(self) -> list[str]:
        return [x.strip() for x in self.signal_timeframes.split(",") if x.strip()]


settings = Settings()
