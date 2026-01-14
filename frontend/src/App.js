import React, { useEffect, useRef, useState, useCallback } from "react";
import "./App.css";

const BACKEND_WS_URL = "ws://localhost:8000/ws";

// Seeded random number generator for consistent grass texture
function seededRandom(seed) {
    const x = Math.sin(seed) * 10000;
    return x - Math.floor(x);
}

// Generate grass texture positions once per grid
function generateGrassTexture(grid, cellSize) {
    const texture = {};
    for (let row = 0; row < grid.length; row++) {
        for (let col = 0; col < grid[row].length; col++) {
            if (grid[row][col] === 1) {
                const key = `${col},${row}`;
                const blades = [];
                // Generate 8 grass blades per cell with deterministic positions
                for (let i = 0; i < 8; i++) {
                    const seed = row * 1000 + col * 100 + i;
                    const offsetX = seededRandom(seed) * (cellSize - 8) + 4;
                    const offsetY =
                        seededRandom(seed + 0.5) * (cellSize - 10) + 2;
                    const height = 6 + seededRandom(seed + 0.3) * 6;
                    const lean = (seededRandom(seed + 0.7) - 0.5) * 4;
                    blades.push({ offsetX, offsetY, height, lean });
                }
                texture[key] = blades;
            }
        }
    }
    return texture;
}

// Check if a cell has an adjacent grass cell in specific directions
function hasAdjacentGrass(grid, col, row, direction) {
    const gridHeight = grid.length;
    const gridWidth = grid[0].length;

    switch (direction) {
        case "top":
            return row > 0 && grid[row - 1][col] === 1;
        case "bottom":
            return row < gridHeight - 1 && grid[row + 1][col] === 1;
        case "left":
            return col > 0 && grid[row][col - 1] === 1;
        case "right":
            return col < gridWidth - 1 && grid[row][col + 1] === 1;
        case "topLeft":
            return row > 0 && col > 0 && grid[row - 1][col - 1] === 1;
        case "topRight":
            return (
                row > 0 && col < gridWidth - 1 && grid[row - 1][col + 1] === 1
            );
        case "bottomLeft":
            return (
                row < gridHeight - 1 && col > 0 && grid[row + 1][col - 1] === 1
            );
        case "bottomRight":
            return (
                row < gridHeight - 1 &&
                col < gridWidth - 1 &&
                grid[row + 1][col + 1] === 1
            );
        default:
            return false;
    }
}

// Draw a rounded rectangle grass cell with corners filled based on adjacent grass
function drawGrassCell(ctx, col, row, cellSize, grid, cornerRadius) {
    const x = col * cellSize;
    const y = row * cellSize;

    // Check which corners should be rounded (only if no adjacent grass on both sides of the corner)
    const hasTop = hasAdjacentGrass(grid, col, row, "top");
    const hasBottom = hasAdjacentGrass(grid, col, row, "bottom");
    const hasLeft = hasAdjacentGrass(grid, col, row, "left");
    const hasRight = hasAdjacentGrass(grid, col, row, "right");
    const hasTopLeft = hasAdjacentGrass(grid, col, row, "topLeft");
    const hasTopRight = hasAdjacentGrass(grid, col, row, "topRight");
    const hasBottomLeft = hasAdjacentGrass(grid, col, row, "bottomLeft");
    const hasBottomRight = hasAdjacentGrass(grid, col, row, "bottomRight");

    // Corner radius for each corner (0 if should be square/filled)
    const tlRadius = hasTop || hasLeft || hasTopLeft ? 0 : cornerRadius;
    const trRadius = hasTop || hasRight || hasTopRight ? 0 : cornerRadius;
    const blRadius = hasBottom || hasLeft || hasBottomLeft ? 0 : cornerRadius;
    const brRadius = hasBottom || hasRight || hasBottomRight ? 0 : cornerRadius;

    ctx.beginPath();

    // Start from top-left, move clockwise
    ctx.moveTo(x + tlRadius, y);

    // Top edge
    ctx.lineTo(x + cellSize - trRadius, y);

    // Top-right corner
    if (trRadius > 0) {
        ctx.arcTo(x + cellSize, y, x + cellSize, y + trRadius, trRadius);
    } else {
        ctx.lineTo(x + cellSize, y);
    }

    // Right edge
    ctx.lineTo(x + cellSize, y + cellSize - brRadius);

    // Bottom-right corner
    if (brRadius > 0) {
        ctx.arcTo(
            x + cellSize,
            y + cellSize,
            x + cellSize - brRadius,
            y + cellSize,
            brRadius,
        );
    } else {
        ctx.lineTo(x + cellSize, y + cellSize);
    }

    // Bottom edge
    ctx.lineTo(x + blRadius, y + cellSize);

    // Bottom-left corner
    if (blRadius > 0) {
        ctx.arcTo(x, y + cellSize, x, y + cellSize - blRadius, blRadius);
    } else {
        ctx.lineTo(x, y + cellSize);
    }

    // Left edge
    ctx.lineTo(x, y + tlRadius);

    // Top-left corner
    if (tlRadius > 0) {
        ctx.arcTo(x, y, x + tlRadius, y, tlRadius);
    } else {
        ctx.lineTo(x, y);
    }

    ctx.closePath();
}

function App() {
    const canvasRef = useRef(null);
    const wsRef = useRef(null);
    const gameStateRef = useRef(null);
    const inputStateRef = useRef({ w: false, a: false, s: false, d: false });
    const mousePositionRef = useRef({ x: 0, y: 0 });
    const [connected, setConnected] = useState(false);
    const [playerHealth, setPlayerHealth] = useState(100);
    const [isDead, setIsDead] = useState(false);
    const [gameStarted, setGameStarted] = useState(false);
    const [username, setUsername] = useState("");
    const [scoreboard, setScoreboard] = useState([]);
    const grassTextureRef = useRef(null);
    const clientIdRef = useRef(
        `player_${Date.now()}_${Math.random().toString(36).substr(2, 9)}`,
    );
    const usernameRef = useRef("");

    // Field of view angle (120 degrees = 2*PI/3 radians)
    const FOV_ANGLE = (Math.PI * 2) / 3;
    // Reduced FOV when in grass (90 degrees)
    const FOV_ANGLE_IN_GRASS = Math.PI / 2;

    // Connect to WebSocket only after game starts
    useEffect(() => {
        if (!gameStarted) return;

        const clientId = clientIdRef.current;
        const ws = new WebSocket(`${BACKEND_WS_URL}/${clientId}`);
        wsRef.current = ws;

        ws.onopen = () => {
            console.log("Connected to game server");
            setConnected(true);
            // Send username as the first message
            ws.send(
                JSON.stringify({
                    type: "set_name",
                    data: { name: usernameRef.current || "Player" },
                }),
            );
        };

        ws.onmessage = (event) => {
            const message = JSON.parse(event.data);
            if (message.type === "init" || message.type === "state") {
                gameStateRef.current = message.data;

                // Generate grass texture positions once when we first get the grid
                if (message.type === "init" && !grassTextureRef.current) {
                    grassTextureRef.current = generateGrassTexture(
                        message.data.grid,
                        message.data.cell_size,
                    );
                }

                // Update scoreboard
                if (message.data.scoreboard) {
                    setScoreboard(message.data.scoreboard);
                }

                // Update player health
                const player = message.data.entities.find(
                    (e) => e.id === clientId,
                );
                if (player) {
                    setPlayerHealth(player.health);
                    setIsDead(player.health <= 0);
                } else if (message.data.player_dead) {
                    // Player was removed from entities (dead)
                    setPlayerHealth(0);
                    setIsDead(true);
                }
            }
        };

        ws.onclose = () => {
            console.log("Disconnected from game server");
            setConnected(false);
        };

        ws.onerror = (error) => {
            console.error("WebSocket error:", error);
        };

        return () => {
            ws.close();
        };
    }, [gameStarted]);

    // Handle keyboard input
    useEffect(() => {
        const handleKeyDown = (e) => {
            if (isDead) return; // Don't accept input when dead
            const key = e.key.toLowerCase();
            if (["w", "a", "s", "d"].includes(key)) {
                if (!inputStateRef.current[key]) {
                    inputStateRef.current[key] = true;
                    if (wsRef.current?.readyState === WebSocket.OPEN) {
                        wsRef.current.send(
                            JSON.stringify({
                                type: "input",
                                data: { [key]: true },
                            }),
                        );
                    }
                }
            }
        };

        const handleKeyUp = (e) => {
            const key = e.key.toLowerCase();
            if (["w", "a", "s", "d"].includes(key)) {
                inputStateRef.current[key] = false;
                if (wsRef.current?.readyState === WebSocket.OPEN) {
                    wsRef.current.send(
                        JSON.stringify({
                            type: "input",
                            data: { [key]: false },
                        }),
                    );
                }
            }
        };

        window.addEventListener("keydown", handleKeyDown);
        window.addEventListener("keyup", handleKeyUp);

        return () => {
            window.removeEventListener("keydown", handleKeyDown);
            window.removeEventListener("keyup", handleKeyUp);
        };
    }, [isDead]);

    // Handle mouse movement for view direction
    const handleMouseMove = useCallback((e) => {
        const canvas = canvasRef.current;
        if (!canvas) return;

        const rect = canvas.getBoundingClientRect();
        const mouseX = e.clientX - rect.left;
        const mouseY = e.clientY - rect.top;

        mousePositionRef.current = { x: mouseX, y: mouseY };

        // Calculate and send view angle if we have the player position
        const state = gameStateRef.current;
        if (!state) return;

        const clientId = clientIdRef.current;
        const player = state.entities.find((e) => e.id === clientId);
        if (!player) return;

        // Calculate angle from player to mouse
        const dx = mouseX - player.x;
        const dy = mouseY - player.y;
        const angle = Math.atan2(dy, dx);

        // Send view angle to server
        if (wsRef.current?.readyState === WebSocket.OPEN) {
            wsRef.current.send(
                JSON.stringify({
                    type: "view_angle",
                    data: { angle },
                }),
            );
        }
    }, []);

    // Handle mouse click for shooting
    const handleCanvasClick = useCallback(
        (e) => {
            if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN)
                return;
            if (isDead) return;

            const canvas = canvasRef.current;
            const rect = canvas.getBoundingClientRect();
            const x = e.clientX - rect.left;
            const y = e.clientY - rect.top;

            wsRef.current.send(
                JSON.stringify({
                    type: "shoot",
                    data: { x, y },
                }),
            );
        },
        [isDead],
    );

    // Handle respawn
    const handleRespawn = useCallback(() => {
        if (wsRef.current?.readyState === WebSocket.OPEN) {
            wsRef.current.send(JSON.stringify({ type: "respawn" }));
            setIsDead(false);
        }
    }, []);

    // Render game
    useEffect(() => {
        if (!gameStarted) return;

        const canvas = canvasRef.current;
        if (!canvas) return;

        const ctx = canvas.getContext("2d");
        let animationFrameId;

        const render = () => {
            const state = gameStateRef.current;
            if (!state) {
                animationFrameId = requestAnimationFrame(render);
                return;
            }

            const {
                grid,
                grid_width,
                grid_height,
                cell_size,
                entities,
                bullets,
                player_id,
                player_grass_patches,
            } = state;

            // Set canvas size
            canvas.width = grid_width * cell_size;
            canvas.height = grid_height * cell_size;

            // Clear canvas
            ctx.fillStyle = "#8B4513"; // Brown dirt
            ctx.fillRect(0, 0, canvas.width, canvas.height);

            // Get player entity and calculate FOV
            const clientId = clientIdRef.current;
            const player = entities.find((e) => e.id === clientId);
            const grassTexture = grassTextureRef.current || {};

            // Check if player is in grass (for reduced FOV)
            let playerInGrass = false;
            if (player) {
                const playerCells = getOccupiedCells(
                    player.x,
                    player.y,
                    player.radius,
                    cell_size,
                    grid_width,
                    grid_height,
                );
                playerCells.forEach(([col, row]) => {
                    if (grid[row] && grid[row][col] === 1) {
                        playerInGrass = true;
                    }
                });
            }

            // Use reduced FOV when in grass
            const currentFOV = playerInGrass ? FOV_ANGLE_IN_GRASS : FOV_ANGLE;

            // Create a set of connected grass cells for quick lookup (for transparency)
            const connectedGrassSet = new Set();
            if (player_grass_patches) {
                player_grass_patches.forEach(([col, row]) => {
                    connectedGrassSet.add(`${col},${row}`);
                });
            }

            // Draw grid cells
            const cornerRadius = cell_size * 0.25; // Corner radius for rounded grass

            for (let row = 0; row < grid_height; row++) {
                for (let col = 0; col < grid_width; col++) {
                    const isGrass = grid[row][col] === 1;
                    if (isGrass) {
                        const key = `${col},${row}`;
                        const isConnectedToPlayer = connectedGrassSet.has(key);

                        // Draw grass base as rounded rectangle
                        // Use transparency if player is in the same connected grass patch
                        ctx.fillStyle = isConnectedToPlayer
                            ? "rgba(45, 90, 29, 0.4)" // Semi-transparent dark green
                            : "#2d5a1d"; // Solid dark green base
                        drawGrassCell(
                            ctx,
                            col,
                            row,
                            cell_size,
                            grid,
                            cornerRadius,
                        );
                        ctx.fill();

                        // Add subtle texture pattern (static)
                        const blades = grassTexture[key] || [];

                        // Draw grass blades (clipped to the rounded shape)
                        ctx.save();
                        drawGrassCell(
                            ctx,
                            col,
                            row,
                            cell_size,
                            grid,
                            cornerRadius,
                        );
                        ctx.clip();

                        blades.forEach((blade) => {
                            const baseX = col * cell_size + blade.offsetX;
                            const baseY =
                                row * cell_size + blade.offsetY + blade.height;

                            ctx.beginPath();
                            ctx.moveTo(baseX - 2, baseY);
                            ctx.quadraticCurveTo(
                                baseX + blade.lean,
                                baseY - blade.height * 0.6,
                                baseX + blade.lean * 0.5,
                                baseY - blade.height,
                            );
                            ctx.quadraticCurveTo(
                                baseX - blade.lean * 0.3,
                                baseY - blade.height * 0.6,
                                baseX + 2,
                                baseY,
                            );
                            // Grass blade color with transparency if connected to player
                            ctx.fillStyle = isConnectedToPlayer
                                ? "rgba(74, 154, 58, 0.5)"
                                : "#4a9a3a";
                            ctx.fill();
                        });
                        ctx.restore();
                    }

                    // Draw grid lines
                    ctx.strokeStyle = "rgba(0, 0, 0, 0.1)";
                    ctx.strokeRect(
                        col * cell_size,
                        row * cell_size,
                        cell_size,
                        cell_size,
                    );
                }
            }

            // Draw entities
            entities.forEach((entity) => {
                const isPlayer = entity.id === player_id;

                // For non-player entities, check visibility from server
                // Server handles grass stealth - entities in grass are hidden
                if (!isPlayer && player) {
                    // If server says not visible (entity is hiding in grass), don't draw
                    if (!entity.visible) {
                        return;
                    }
                }

                const viewAngle = entity.view_angle || 0;

                // Check if entity is in grass (for transparency effect)
                const entityCells = getOccupiedCells(
                    entity.x,
                    entity.y,
                    entity.radius,
                    cell_size,
                    grid_width,
                    grid_height,
                );
                const entityInGrass = entityCells.some(
                    ([col, row]) => grid[row] && grid[row][col] === 1,
                );

                // Draw entity circle with transparency if in grass (stealth indicator)
                ctx.beginPath();
                ctx.arc(entity.x, entity.y, entity.radius, 0, Math.PI * 2);

                if (isPlayer) {
                    // Player: blue, semi-transparent if in grass
                    ctx.fillStyle = entityInGrass
                        ? "rgba(65, 105, 225, 0.5)"
                        : "#4169E1"; // Royal blue
                    ctx.strokeStyle = entityInGrass
                        ? "rgba(30, 58, 138, 0.5)"
                        : "#1E3A8A";
                } else {
                    // Enemy: red, semi-transparent if in grass
                    ctx.fillStyle = entityInGrass
                        ? "rgba(220, 20, 60, 0.5)"
                        : entity.visible
                          ? "#DC143C"
                          : "rgba(220, 20, 60, 0.3)";
                    ctx.strokeStyle = entityInGrass
                        ? "rgba(139, 0, 0, 0.5)"
                        : "#8B0000";
                }

                ctx.fill();
                ctx.lineWidth = 2;
                ctx.stroke();

                // Draw direction indicator (small line showing facing direction)
                ctx.beginPath();
                ctx.moveTo(entity.x, entity.y);
                ctx.lineTo(
                    entity.x + Math.cos(viewAngle) * (entity.radius + 8),
                    entity.y + Math.sin(viewAngle) * (entity.radius + 8),
                );
                ctx.strokeStyle = entityInGrass
                    ? "rgba(255, 255, 255, 0.6)"
                    : "#FFFFFF";
                ctx.lineWidth = 3;
                ctx.stroke();

                // Draw health bar
                const healthBarWidth = entity.radius * 2;
                const healthBarHeight = 6;
                const healthPercent = entity.health / entity.max_health;

                ctx.fillStyle = entityInGrass
                    ? "rgba(51, 51, 51, 0.7)"
                    : "#333";
                ctx.fillRect(
                    entity.x - healthBarWidth / 2,
                    entity.y - entity.radius - 12,
                    healthBarWidth,
                    healthBarHeight,
                );

                // Health bar color with transparency when in grass
                if (entityInGrass) {
                    if (healthPercent > 0.5) {
                        ctx.fillStyle = "rgba(50, 205, 50, 0.7)";
                    } else if (healthPercent > 0.25) {
                        ctx.fillStyle = "rgba(255, 165, 0, 0.7)";
                    } else {
                        ctx.fillStyle = "rgba(255, 0, 0, 0.7)";
                    }
                } else {
                    ctx.fillStyle =
                        healthPercent > 0.5
                            ? "#32CD32"
                            : healthPercent > 0.25
                              ? "#FFA500"
                              : "#FF0000";
                }
                ctx.fillRect(
                    entity.x - healthBarWidth / 2,
                    entity.y - entity.radius - 12,
                    healthBarWidth * healthPercent,
                    healthBarHeight,
                );
            });

            // Draw bullets
            bullets.forEach((bullet) => {
                ctx.beginPath();
                ctx.arc(bullet.x, bullet.y, bullet.radius, 0, Math.PI * 2);
                ctx.fillStyle = "#FFD700"; // Gold
                ctx.fill();
                ctx.strokeStyle = "#B8860B";
                ctx.lineWidth = 1;
                ctx.stroke();
            });

            // Draw fog of war overlay - black for areas outside FOV only
            // Grass no longer creates fog - it just hides enemies (handled by server visibility)
            if (player) {
                const viewAngle = player.view_angle || 0;

                const maxRadius = Math.max(canvas.width, canvas.height) * 1.5;
                const startAngle = viewAngle - currentFOV / 2;
                const endAngle = viewAngle + currentFOV / 2;

                // Create mask canvas for the black FOV overlay (completely outside FOV)
                const blackMaskCanvas = document.createElement("canvas");
                blackMaskCanvas.width = canvas.width;
                blackMaskCanvas.height = canvas.height;
                const blackMaskCtx = blackMaskCanvas.getContext("2d");

                // Start with full black for areas outside FOV
                blackMaskCtx.fillStyle = "rgba(0, 0, 0, 1)";
                blackMaskCtx.fillRect(0, 0, canvas.width, canvas.height);

                // Cut out the FOV cone
                blackMaskCtx.globalCompositeOperation = "destination-out";
                blackMaskCtx.fillStyle = "rgba(255, 255, 255, 1)";

                // Draw the full FOV cone with smooth curves
                blackMaskCtx.beginPath();
                blackMaskCtx.moveTo(player.x, player.y);
                blackMaskCtx.arc(
                    player.x,
                    player.y,
                    maxRadius,
                    startAngle,
                    endAngle,
                );
                blackMaskCtx.closePath();
                blackMaskCtx.fill();

                // Small radius always visible around player (with soft edge)
                const playerVisRadius = player.radius + 15;
                const gradient = blackMaskCtx.createRadialGradient(
                    player.x,
                    player.y,
                    player.radius,
                    player.x,
                    player.y,
                    playerVisRadius,
                );
                gradient.addColorStop(0, "rgba(255, 255, 255, 1)");
                gradient.addColorStop(1, "rgba(255, 255, 255, 1)");
                blackMaskCtx.fillStyle = gradient;
                blackMaskCtx.beginPath();
                blackMaskCtx.arc(
                    player.x,
                    player.y,
                    playerVisRadius,
                    0,
                    Math.PI * 2,
                );
                blackMaskCtx.fill();

                // Draw the black (outside FOV) overlay
                ctx.drawImage(blackMaskCanvas, 0, 0);
            }

            animationFrameId = requestAnimationFrame(render);
        };

        render();

        return () => {
            cancelAnimationFrame(animationFrameId);
        };
    }, [gameStarted]);

    // Handle start game with username
    const handleStartGame = () => {
        const trimmedName = username.trim();
        usernameRef.current = trimmedName || "Player";
        setGameStarted(true);
    };

    // Handle Enter key on username input
    const handleUsernameKeyPress = (e) => {
        if (e.key === "Enter") {
            handleStartGame();
        }
    };

    // Start screen before game begins
    if (!gameStarted) {
        return (
            <div className="game-container">
                <div className="start-screen">
                    <h1 className="game-title">2D Top-Down Shooter</h1>
                    <div className="game-description">
                        <p>
                            Battle enemies in a tactical arena with stealth
                            mechanics!
                        </p>
                        <div className="feature-list">
                            <div className="feature">
                                <span className="feature-icon">🎮</span>
                                <span>Use WASD to move</span>
                            </div>
                            <div className="feature">
                                <span className="feature-icon">🎯</span>
                                <span>Click to shoot</span>
                            </div>
                            <div className="feature">
                                <span className="feature-icon">🌿</span>
                                <span>Hide in grass for stealth</span>
                            </div>
                            <div className="feature">
                                <span className="feature-icon">⚠️</span>
                                <span>Bullets can hit through grass!</span>
                            </div>
                            <div className="feature">
                                <span className="feature-icon">👁️</span>
                                <span>
                                    120° FOV - enemies in grass are hidden!
                                </span>
                            </div>
                        </div>
                    </div>
                    <div className="username-input-container">
                        <label htmlFor="username" className="username-label">
                            Enter your name:
                        </label>
                        <input
                            type="text"
                            id="username"
                            className="username-input"
                            value={username}
                            onChange={(e) => setUsername(e.target.value)}
                            onKeyPress={handleUsernameKeyPress}
                            placeholder="Player"
                            maxLength={20}
                            autoFocus
                        />
                    </div>
                    <button className="play-button" onClick={handleStartGame}>
                        Play Game
                    </button>
                </div>
            </div>
        );
    }

    return (
        <div className="game-container">
            <div className="game-header">
                <h1>2D Top-Down Shooter</h1>
                <div className="status">
                    {connected ? (
                        <span className="connected">● Connected</span>
                    ) : (
                        <span className="disconnected">● Connecting...</span>
                    )}
                </div>
                <div className="health-display">Health: {playerHealth}</div>
                <div className="controls-info">
                    <span>WASD - Move</span>
                    <span>Left Click - Shoot</span>
                    <span className="grass-info">
                        🌿 Green = Grass (stealth)
                    </span>
                </div>
            </div>

            <div className="game-content">
                <div className="scoreboard">
                    <h3>🎯 Alive</h3>
                    <div className="scoreboard-section">
                        <h4>Players</h4>
                        {scoreboard
                            .filter((entry) => entry.is_player && entry.alive)
                            .map((entry) => (
                                <div
                                    key={entry.id}
                                    className={`scoreboard-entry player ${entry.id === clientIdRef.current ? "current-player" : ""}`}
                                >
                                    <span className="entry-name">
                                        {entry.name}
                                    </span>
                                    <span className="entry-health">
                                        {entry.health}/{entry.max_health}
                                    </span>
                                </div>
                            ))}
                        {scoreboard.filter(
                            (entry) => entry.is_player && entry.alive,
                        ).length === 0 && (
                            <div className="scoreboard-empty">No players</div>
                        )}
                    </div>
                    <div className="scoreboard-section">
                        <h4>Enemies</h4>
                        {scoreboard
                            .filter((entry) => !entry.is_player && entry.alive)
                            .map((entry) => (
                                <div
                                    key={entry.id}
                                    className="scoreboard-entry enemy"
                                >
                                    <span className="entry-name">
                                        {entry.name}
                                    </span>
                                    <span className="entry-health">
                                        {entry.health}/{entry.max_health}
                                    </span>
                                </div>
                            ))}
                        {scoreboard.filter(
                            (entry) => !entry.is_player && entry.alive,
                        ).length === 0 && (
                            <div className="scoreboard-empty">
                                All defeated!
                            </div>
                        )}
                    </div>
                </div>

                <div className="canvas-container">
                    <canvas
                        ref={canvasRef}
                        onClick={handleCanvasClick}
                        onMouseMove={handleMouseMove}
                        style={{ cursor: "crosshair" }}
                    />

                    {isDead && (
                        <div className="death-overlay">
                            <div className="death-message">
                                <h2>You Died!</h2>
                                <button onClick={handleRespawn}>Respawn</button>
                            </div>
                        </div>
                    )}
                </div>
            </div>

            <div className="game-footer">
                <p>
                    <strong>Field of View:</strong> You can only see within a
                    120° cone (90° when in grass). Areas outside your view are
                    darkened.
                </p>
                <p>
                    <strong>Grass Stealth:</strong> Enemies in grass are
                    completely hidden unless you are in the same grass patch!
                    Bullets can still hit through grass!
                </p>
            </div>
        </div>
    );
}

// Helper function to calculate occupied cells
function getOccupiedCells(x, y, radius, cellSize, gridWidth, gridHeight) {
    const cells = [];
    const minCol = Math.max(0, Math.floor((x - radius) / cellSize));
    const maxCol = Math.min(gridWidth - 1, Math.floor((x + radius) / cellSize));
    const minRow = Math.max(0, Math.floor((y - radius) / cellSize));
    const maxRow = Math.min(
        gridHeight - 1,
        Math.floor((y + radius) / cellSize),
    );

    for (let row = minRow; row <= maxRow; row++) {
        for (let col = minCol; col <= maxCol; col++) {
            const cellX = col * cellSize;
            const cellY = row * cellSize;
            const closestX = Math.max(cellX, Math.min(x, cellX + cellSize));
            const closestY = Math.max(cellY, Math.min(y, cellY + cellSize));
            const dist = Math.sqrt((x - closestX) ** 2 + (y - closestY) ** 2);
            if (dist <= radius) {
                cells.push([col, row]);
            }
        }
    }
    return cells;
}

export default App;
