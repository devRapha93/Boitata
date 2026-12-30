"""Configuração lida de variáveis de ambiente (arquivo .env na raiz do projeto)."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class BBox(tuple):
    """(oeste, sul, leste, norte) em graus decimais, WGS84."""

    @property
    def oeste(self) -> float:
        return self[0]

    @property
    def sul(self) -> float:
        return self[1]

    @property
    def leste(self) -> float:
        return self[2]

    @property
    def norte(self) -> float:
        return self[3]

    def contem(self, lat: float, lon: float) -> bool:
        return self.sul <= lat <= self.norte and self.oeste <= lon <= self.leste

    def como_firms(self) -> str:
        return f"{self.oeste},{self.sul},{self.leste},{self.norte}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+psycopg://boitata:boitata@localhost:5432/boitata"
    log_level: str = "INFO"

    # Caixa que envolve os municípios monitorados do Baixo Amazonas (Santarém, FLONA,
    # Monte Alegre a Porto de Moz, BR-163, Transamazônica). scripts/carregar_regiao.py
    # sugere o valor exato a partir dos limites do IBGE.
    regiao_bbox: str = Field(default="-56.6,-6.0,-51.5,1.2")

    firms_map_key: str = ""
    firms_fontes: str = "VIIRS_SNPP_NRT,VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT,MODIS_NRT"
    firms_intervalo_min: int = 10

    inpe_base_url: str = "https://dataserver-coids.inpe.br/queimadas/queimadas/focos/csv/10min"
    inpe_intervalo_min: int = 10
    inpe_arquivos_por_rodada: int = 6  # últimos 60 min

    goes_bucket: str = "noaa-goes19"
    goes_produto: str = "ABI-L2-FDCF"
    goes_intervalo_min: int = 5
    goes_mascaras_aceitas: str = "10,11,13,14,30,31,33,34"

    vento_passo_graus: float = 0.5  # região grande: 0,5° mantém a cota do Open-Meteo folgada
    vento_cache_min: int = 60
    vento_horas_previsao: int = 25  # índice 24 = daqui a 24 h, alinhado à previsão do ar

    # --- Sensores de PM2.5 em solo (ver README, seção "Medições") ---
    # Chave de leitura gratuita em https://develop.purpleair.com. Vazio = sem sensores.
    purpleair_chave: str = ""
    purpleair_intervalo_min: int = 15
    # Sensor a até esta distância da sede representa a cidade.
    sensores_raio_cidade_km: float = 20.0
    # A correção do modelo por um sensor vale, enfraquecendo, até esta distância.
    ajuste_raio_km: float = 80.0

    # --- Notificações (ver docs e README, seção "Alertas") ---
    # Endereço público do mapa, usado nos links das mensagens.
    base_url: str = "http://localhost:8000"
    # Assina os links de confirmação e de cancelamento. Gere com scripts/gerar_chaves.py.
    segredo_app: str = ""
    fuso: str = "America/Santarem"
    vapid_privada: str = ""
    vapid_publica: str = ""
    vapid_contato: str = "mailto:alertas@boitata.local"
    telegram_bot_token: str = ""
    telegram_admin_chat_id: str = ""  # recebe "fonte parada"; descubra com /id no bot
    smtp_host: str = "smtp-relay.brevo.com"
    smtp_porta: int = 587
    smtp_usuario: str = ""
    smtp_senha: str = ""
    email_remetente: str = ""  # ex.: Boitatá <alertas@seudominio.com.br>
    # Conta de serviço do Firebase (JSON), para o push do app. Caminho dentro do container.
    fcm_credenciais: str = ""
    equipe_codigo: str = ""  # código dado a brigada, ICMBio e Saúde
    alertas_teto_hora: int = 6

    @field_validator("regiao_bbox")
    @classmethod
    def _valida_bbox(cls, v: str) -> str:
        partes = [float(p) for p in v.split(",")]
        if len(partes) != 4 or partes[0] >= partes[2] or partes[1] >= partes[3]:
            raise ValueError("REGIAO_BBOX deve ser 'oeste,sul,leste,norte'")
        return v

    @property
    def bbox(self) -> BBox:
        return BBox(float(p) for p in self.regiao_bbox.split(","))

    @property
    def lista_firms_fontes(self) -> list[str]:
        return [f.strip() for f in self.firms_fontes.split(",") if f.strip()]

    @property
    def push_ativo(self) -> bool:
        return bool(self.vapid_privada and self.vapid_publica)

    @property
    def telegram_ativo(self) -> bool:
        return bool(self.telegram_bot_token)

    @property
    def fcm_ativo(self) -> bool:
        return bool(self.fcm_credenciais) and Path(self.fcm_credenciais).is_file()

    @property
    def email_ativo(self) -> bool:
        return bool(self.smtp_usuario and self.smtp_senha and self.email_remetente)

    @property
    def lista_mascaras_goes(self) -> set[int]:
        return {int(m) for m in self.goes_mascaras_aceitas.split(",") if m.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()
