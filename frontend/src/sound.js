// Sons do tabuleiro: WAVs suaves sintetizados localmente em assets/sounds (nada copiado de terceiros).
export class SoundBoard {
  constructor() {
    this.enabled = true;
    this.volume = 0.75;
    this.cache = new Map();
    this.ctx = null;
  }

  async preload() {
    const names = ['move-self', 'move-opponent', 'move-check', 'capture', 'castle', 'promote', 'game-start', 'game-end', 'illegal'];
    await Promise.all(names.map(async (n) => {
      try {
        const resp = await fetch(`assets/sounds/${n}.wav`);
        if (!resp.ok) return;
        this.cache.set(n, await resp.arrayBuffer());
      } catch (e) { /* ignora som ausente */ }
    }));
  }

  unlock() {
    if (!this.ctx) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      this.ctx = new Ctx();
    }
    if (this.ctx.state === 'suspended') this.ctx.resume().catch(() => {});
  }

  play(name, delay = 0) {
    if (!this.enabled) return;
    const data = this.cache.get(name);
    if (!data || !this.ctx) return;
    const start = () => {
      this.ctx.decodeAudioData(data.slice(0)).then((buffer) => {
        const src = this.ctx.createBufferSource();
        const gain = this.ctx.createGain();
        gain.gain.value = this.volume;
        src.buffer = buffer;
        src.connect(gain).connect(this.ctx.destination);
        src.start(this.ctx.currentTime + delay);
        src.onended = () => { src.disconnect(); gain.disconnect(); };
      }).catch(() => {});
    };
    if (this.ctx.state === 'suspended') this.ctx.resume().then(start).catch(() => {});
    else start();
  }
}


// Instancia global compartilhada entre o jogo e o painel de treino.
export const sound = new SoundBoard();
