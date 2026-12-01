// src\pages\PerfilJogador\effects\vortex\FrostEffect.jsx

import React from "react";

const flocos = Array.from({ length: 130 });
const cristais = Array.from({ length: 24 });
const particulas = Array.from({ length: 55 });
const rastros = Array.from({ length: 12 });
const fragmentos = Array.from({ length: 32 });
const auroras = Array.from({ length: 6 });

const FrostEffect = () => {
    return (
        <div className="frost-arctic">

            {/* ATMOSFERA GLACIAL */}

            <div className="frost-atmosphere">
                <span className="frost-mist frost-mist-one" />
                <span className="frost-mist frost-mist-two" />
                <span className="frost-mist frost-mist-three" />
                <span className="frost-mist frost-mist-four" />
                <span className="frost-mist frost-mist-five" />
            </div>

            {/* AURORA BOREAL */}

            <div className="frost-aurora">
                {auroras.map((_, i) => (
                    <span
                        key={`frost-aurora-${i}`}
                        className={`frost-aurora-band frost-aurora-${i + 1}`}
                        style={{
                            "--delay": `${i * 1.7}s`,
                            "--duration": `${12 + (i % 4) * 3}s`,
                            "--x": `${(i * 23 + 5) % 100}%`,
                            "--y": `${(i * 17 + 3) % 70}%`,
                        }}
                    />
                ))}
            </div>

            {/* NEVASCA DISTANTE */}

            <div className="frost-snowfield">
                {flocos.map((_, i) => (
                    <span
                        key={`frost-snow-${i}`}
                        className={`frost-snowflake ${i % 12 === 0 ? "frost-snowflake-large" : ""}`}
                        style={{
                            "--x": `${(i * 43 + 7) % 100}%`,
                            "--y": `${(i * 67 + 11) % 100}%`,
                            "--size": `${2 + (i % 4)}px`,
                            "--delay": `${(i * 0.23) % 12}s`,
                            "--duration": `${5 + (i % 8)}s`,
                            "--drift": `${((i % 7) - 3) * 18}px`,
                        }}
                    />
                ))}
            </div>

            {/* NÚCLEO GLACIAL */}

            <div className="frost-core">

                <div className="frost-core-shadow" />

                <div className="frost-core-glow" />

                <div className="frost-core-crystal">
                    <span className="frost-crystal-layer frost-crystal-layer-one" />
                    <span className="frost-crystal-layer frost-crystal-layer-two" />
                    <span className="frost-crystal-layer frost-crystal-layer-three" />
                    <span className="frost-crystal-layer frost-crystal-layer-four" />
                </div>

                <div className="frost-core-ring frost-core-ring-outer" />
                <div className="frost-core-ring frost-core-ring-middle" />
                <div className="frost-core-ring frost-core-ring-inner" />

                <div className="frost-core-energy frost-energy-one" />
                <div className="frost-core-energy frost-energy-two" />
                <div className="frost-core-energy frost-energy-three" />

                <div className="frost-core-pulse">
                    <span />
                    <span />
                    <span />
                </div>

                <div className="frost-core-flare frost-flare-one" />
                <div className="frost-core-flare frost-flare-two" />

            </div>

            {/* CRISTAIS GIGANTES */}

            <div className="frost-crystal-field">
                {cristais.map((_, i) => (
                    <span
                        key={`frost-crystal-${i}`}
                        className={`frost-crystal frost-crystal-${i % 5}`}
                        style={{
                            "--x": `${(i * 41 + 3) % 100}%`,
                            "--y": `${(i * 59 + 13) % 100}%`,
                            "--size": `${20 + (i % 6) * 13}px`,
                            "--delay": `${(i * 0.61) % 10}s`,
                            "--duration": `${8 + (i % 7)}s`,
                            "--rotation": `${(i * 47) % 360}deg`,
                        }}
                    />
                ))}
            </div>

            {/* VENTOS POLARES */}

            <div className="frost-wind-field">
                {rastros.map((_, i) => (
                    <span
                        key={`frost-wind-${i}`}
                        className={`frost-wind frost-wind-${i % 4}`}
                        style={{
                            "--x": `${(i * 37 + 9) % 100}%`,
                            "--y": `${(i * 53 + 5) % 100}%`,
                            "--angle": `${(i * 29 + 170) % 360}deg`,
                            "--delay": `${(i * 0.72) % 8}s`,
                            "--duration": `${3 + (i % 5)}s`,
                            "--length": `${60 + (i % 6) * 45}px`,
                        }}
                    />
                ))}
            </div>

            {/* FRAGMENTOS DE GELO */}

            <div className="frost-debris">
                {fragmentos.map((_, i) => (
                    <span
                        key={`frost-debris-${i}`}
                        className={`frost-shard frost-shard-${i % 6}`}
                        style={{
                            "--x": `${(i * 47 + 6) % 100}%`,
                            "--y": `${(i * 71 + 9) % 100}%`,
                            "--size": `${4 + (i % 8) * 2}px`,
                            "--delay": `${(i * 0.39) % 11}s`,
                            "--duration": `${6 + (i % 9)}s`,
                            "--rotation": `${i * 43}deg`,
                        }}
                    />
                ))}
            </div>

            {/* GELO SE FORMANDO NAS BORDAS */}

            <div className="frost-edge-formation">
                <span className="frost-edge frost-edge-top" />
                <span className="frost-edge frost-edge-bottom" />
                <span className="frost-edge frost-edge-left" />
                <span className="frost-edge frost-edge-right" />

                <span className="frost-edge-spike frost-spike-one" />
                <span className="frost-edge-spike frost-spike-two" />
                <span className="frost-edge-spike frost-spike-three" />
                <span className="frost-edge-spike frost-spike-four" />
            </div>

            {/* PARTÍCULAS GLACIAIS */}

            <div className="frost-particles">
                {particulas.map((_, i) => (
                    <span
                        key={`frost-particle-${i}`}
                        className={`frost-particle ${i % 10 === 0 ? "frost-particle-bright" : ""}`}
                        style={{
                            "--x": `${(i * 31 + 17) % 100}%`,
                            "--y": `${(i * 73 + 4) % 100}%`,
                            "--size": `${1 + (i % 3)}px`,
                            "--delay": `${(i * 0.31) % 9}s`,
                            "--duration": `${4 + (i % 7)}s`,
                        }}
                    />
                ))}
            </div>

            {/* ESTALOS DE GELO */}

            <div className="frost-ice-streaks">
                {fragmentos.slice(0, 18).map((_, i) => (
                    <span
                        key={`frost-streak-${i}`}
                        className="frost-ice-streak"
                        style={{
                            "--x": `${(i * 53 + 11) % 100}%`,
                            "--y": `${(i * 37 + 8) % 100}%`,
                            "--angle": `${(i * 67 + 20) % 360}deg`,
                            "--delay": `${(i * 0.53) % 8}s`,
                            "--duration": `${2.5 + (i % 5)}s`,
                        }}
                    />
                ))}
            </div>

            {/* RAJADAS DE NEVE */}

            <div className="frost-blizzards">
                <span className="frost-blizzard frost-blizzard-one" />
                <span className="frost-blizzard frost-blizzard-two" />
                <span className="frost-blizzard frost-blizzard-three" />
                <span className="frost-blizzard frost-blizzard-four" />
            </div>

            {/* CRISTAIS SUSPENSOS */}

            <div className="frost-floating-crystals" aria-hidden="true">
                <span className="frost-floating-crystal floating-crystal-one">❄</span>
                <span className="frost-floating-crystal floating-crystal-two">❅</span>
                <span className="frost-floating-crystal floating-crystal-three">❆</span>
                <span className="frost-floating-crystal floating-crystal-four">❄</span>
                <span className="frost-floating-crystal floating-crystal-five">❅</span>
                <span className="frost-floating-crystal floating-crystal-six">❆</span>
            </div>

            {/* RACHADURAS CONGELADAS */}

            <div className="frost-cracks">
                <span className="frost-crack frost-crack-one" />
                <span className="frost-crack frost-crack-two" />
                <span className="frost-crack frost-crack-three" />
                <span className="frost-crack frost-crack-four" />
            </div>

            {/* EXPLOSÕES DE LUZ */}

            <div className="frost-flashes">
                <span className="frost-flash frost-flash-one" />
                <span className="frost-flash frost-flash-two" />
                <span className="frost-flash frost-flash-three" />
                <span className="frost-flash frost-flash-four" />
            </div>

            {/* ONDAS DE FRIO */}

            <div className="frost-cold-waves">
                <span className="frost-cold-wave cold-wave-one" />
                <span className="frost-cold-wave cold-wave-two" />
                <span className="frost-cold-wave cold-wave-three" />
            </div>

            {/* NEBLINA RASTEIRA */}

            <div className="frost-ground-fog">
                <span className="frost-ground-layer frost-ground-one" />
                <span className="frost-ground-layer frost-ground-two" />
                <span className="frost-ground-layer frost-ground-three" />
            </div>

            {/* ILUMINAÇÃO GLACIAL FINAL */}

            <div className="frost-screen-overlay" />
            <div className="frost-vignette" />
            <div className="frost-edge-glow" />
            <div className="frost-lightning-flash" />

        </div>
    );
};

export default FrostEffect;