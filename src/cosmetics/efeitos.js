// src\cosmetics\efeitos.js

export const EFEITOS = {

    "Aura Arcana": {
        background: "linear-gradient(135deg,#221133,#111827)",
        cardGlow: "0 0 20px #8b5cf6",
        nomeGlow: "0 0 12px #b05cff",

        accent: "#8b5cf6",
        overlay: "radial-gradient(circle at 50% 20%, rgba(176,92,255,.35), transparent 65%)",

        animation: "pulse"
    },

    "Maré Divina": {
        background: "linear-gradient(135deg,#00334d,#111827)",
        cardGlow: "0 0 25px #00bfff",
        nomeGlow: "0 0 12px #00d5ff",

        accent: "#00d5ff",
        overlay: "linear-gradient(180deg, rgba(0,213,255,.18), transparent)",

        animation: "wave"
    },

    "Explosão Total": {
        background: "linear-gradient(135deg,#3b0a00,#111827)",
        cardGlow: "0 0 30px #ff0000",
        nomeGlow: "0 0 12px #ff9800",

        accent: "#ff5722",
        overlay: "radial-gradient(circle, rgba(255,152,0,.30), transparent 70%)",

        animation: "blast"
    },

    "Velocidade Máxima": {
        background: "linear-gradient(135deg,#0d1b2a,#111827)",
        cardGlow: "0 0 30px #003cff",
        nomeGlow: "0 0 12px #00ccff",

        accent: "#00ccff",
        overlay: "linear-gradient(45deg, transparent 30%, rgba(128,216,255,.20) 50%, transparent 70%)",

        animation: "speed"
    },

    "Fumaça da Gaviões": {
        background: "linear-gradient(135deg,#202020,#111827)",
        cardGlow: "0 0 25px #bdbdbd",
        nomeGlow: "0 0 10px #ffffff",

        accent: "#d5d5d5",
        overlay: "radial-gradient(circle at center, rgba(255,255,255,.12), transparent 70%)",

        animation: "smoke"
    },

    "Maldição do Kraken": {
        background: "linear-gradient(135deg,#04141f,#111827)",
        cardGlow: "0 0 35px #20c5b7",
        nomeGlow: "0 0 15px #4dc7ff",

        accent: "#3aa9b7",
        overlay: "radial-gradient(circle at bottom, rgba(58, 154, 183, 0.3), transparent 70%)",

        animation: "kraken"
    },

    "Fúria dos Raios": {
        background: "linear-gradient(135deg,#0d1b2a,#1b263b)",
        cardGlow: "0 0 22px #42a5f5",
        nomeGlow: "0 0 12px #90caf9",
        accent: "#42a5f5",
        overlay: "radial-gradient(circle at top, rgba(66,165,245,.30), transparent 65%)",
        animation: "lightning"
    },

    "Constelação Celeste": {
        background: "linear-gradient(135deg,#00173a,#003e91)",
        cardGlow: "0 0 22px #3fa9ff",
        nomeGlow: "0 0 14px #89d4ff",
        accent: "#2196f3",
        overlay:
            "radial-gradient(circle at 50% 20%, rgba(255,255,255,.12), transparent 70%)",
        animation: "constellation"

    },

    "Caravela Cruzmaltina": {
        background: "linear-gradient(135deg,#050505,#111827,#050505)",
        cardGlow:
            "0 0 25px #ffffff, 0 0 50px rgba(255,255,255,.25)",
        nomeGlow:
            "0 0 18px #ffffff, 0 0 30px rgba(255,255,255,.35)",
        accent: "#ffffff",
        overlay:
            "linear-gradient(135deg, transparent 35%, rgba(255,255,255,.12) 45%, transparent 55%), radial-gradient(circle at 50% 70%, rgba(255,255,255,.15), transparent 65%)",
        animation: "caravela-animation"

    },

    "Aura Genesis": {
        background: "linear-gradient(135deg,#0f0900,#241700,#120b00)",
        cardGlow: "0 0 18px #FFD700, 0 0 40px #FFC107, 0 0 70px rgba(255,215,0,.35)",
        nomeGlow: "0 0 12px #FFF3B0, 0 0 24px #FFD700, 0 0 40px rgba(255,215,0,.55)",
        accent: "#FFD700",
        overlay: "linear-gradient(135deg, transparent 28%, rgba(255,223,90,.18) 45%, rgba(255,245,180,.22) 50%, rgba(255,223,90,.18) 55%, transparent 72%), radial-gradient(circle at 50% 45%, rgba(255,235,150,.18), transparent 70%)",
        animation: "aura-genesis-animation"
    },

    "Operação Boina Verde": {
        background: "linear-gradient(135deg,#050a06,#101b0a,#071008)",
        cardGlow: "0 0 25px #526d19, 0 0 50px rgba(127,150,43,.35)",
        nomeGlow: "0 0 18px #a7c957",
        accent: "#8fae32",
        overlay: "radial-gradient(circle at 50% 40%, rgba(143,174,50,.18), transparent 70%)",
        animation: "sentinela"
    },

    "Despertar do Leviatã": {
        background: "linear-gradient(135deg,#00110b,#02281d)",
        cardGlow: "0 0 30px #00ff99",
        nomeGlow: "0 0 18px #7dffcb",
        accent: "#00ff99",
        overlay:
            "radial-gradient(circle at 50% 35%, rgba(0,255,153,.22), transparent 70%)",
        animation: "leviathan"
    },

    "Circuito Optimus": {
        background: "linear-gradient(135deg, #001a0b, #003d1c)",
        cardGlow: "0 0 18px rgba(0,255,102,.65), 0 0 40px rgba(0,255,102,.35), inset 0 0 25px rgba(0,255,102,.08)",
        nomeGlow: "0 0 12px #ffffff, 0 0 24px #00ff66",
        accent: "#00ff66",
        overlay: "radial-gradient(circle at 50% 45%, rgba(0,255,102,.22), transparent 55%), radial-gradient(circle at 50% 50%, rgba(255,255,255,.06), transparent 70%)",
        animation: "optimus"
    },

    "Fundo da Grota": {
        background: "linear-gradient(135deg, #120b07, #2b180e, #3d2414)",
        cardGlow: "0 0 12px rgba(169,122,68,.6), 0 0 30px rgba(64,39,15,.5), inset 0 0 25px rgba(244,177,104,.1)",
        nomeGlow: "0 0 8px #fdf3d8, 0 0 20px #dcae6e, 0 0 35px rgba(217,122,62,.45)",
        accent: "#dcae6e",
        overlay: "radial-gradient(circle at 50% 40%, rgba(244,177,104,.18), transparent 52%), radial-gradient(circle at 50% 75%, rgba(169,122,68,.12), transparent 60%), radial-gradient(circle at 50% 100%, rgba(0,0,0,.5), transparent 70%)",
        animation: "gauderio"
    },

    "Protocolo Nexus": {
        background: "linear-gradient(135deg, #00142e, #003b73)",
        cardGlow: "0 0 18px rgba(0,174,255,.70), 0 0 40px rgba(0,110,255,.38), inset 0 0 25px rgba(0,174,255,.08)",
        nomeGlow: "0 0 12px #ffffff, 0 0 24px #00aeff, 0 0 45px rgba(0,174,255,.65)",
        accent: "#00aeff",
        overlay: "radial-gradient(circle at 50% 45%, rgba(0,174,255,.24), transparent 55%), radial-gradient(circle at 50% 50%, rgba(255,255,255,.07), transparent 70%)",
        animation: "nexus-effect"
    },

    "Colapso Vortex": {
        background: "linear-gradient(135deg, #170025, #450078)",
        cardGlow: "0 0 18px rgba(160,32,240,.70), 0 0 40px rgba(120,0,255,.38), inset 0 0 25px rgba(224,64,251,.08)",
        nomeGlow: "0 0 12px #ffffff, 0 0 24px #A020F0, 0 0 45px rgba(160,32,240,.65)",
        accent: "#A020F0",
        overlay: "radial-gradient(circle at 50% 45%, rgba(160,32,240,.24), transparent 55%), radial-gradient(circle at 50% 50%, rgba(224,64,251,.07), transparent 70%)",
        animation: "vortex-effect"
    },

    "Zero Kelvin": {
        background: "linear-gradient(135deg, #00121F, #003B5C)",
        cardGlow: "0 0 18px rgba(0,191,255,.70), 0 0 40px rgba(0,120,255,.38), inset 0 0 25px rgba(180,240,255,.08)",
        nomeGlow: "0 0 12px #ffffff, 0 0 24px #00BFFF, 0 0 45px rgba(0,191,255,.65)",
        accent: "#00BFFF",
        overlay: "radial-gradient(circle at 50% 45%, rgba(0,191,255,.24), transparent 55%), radial-gradient(circle at 50% 50%, rgba(180,240,255,.07), transparent 70%)",
        animation: "frost-effect"
    },

    default: {
        background: "#111827",
        cardGlow: "none",
        nomeGlow: "none",

        accent: "#ffffff",
        overlay: "none",

        animation: null
    }
};