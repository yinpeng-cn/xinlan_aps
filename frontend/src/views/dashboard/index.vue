<template>
  <div class="dashboard-container">
    <div class="flip-clock">
      <div class="flip-item">
        <div class="flip-digit">{{ time.hh }}</div>
      </div>
      <div class="colon">:</div>
      <div class="flip-item">
        <div class="flip-digit">{{ time.mm }}</div>
      </div>
      <div class="colon">:</div>
      <div class="flip-item">
        <div class="flip-digit">{{ time.ss }}</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted } from "vue";

defineOptions({
  name: "Home",
  inheritAttrs: false,
});

const time = ref({
  hh: "00",
  mm: "00",
  ss: "00",
});

let timer: NodeJS.Timeout | null = null;

const updateTime = () => {
  const now = new Date();
  time.value.hh = String(now.getHours()).padStart(2, "0");
  time.value.mm = String(now.getMinutes()).padStart(2, "0");
  time.value.ss = String(now.getSeconds()).padStart(2, "0");
};

onMounted(() => {
  updateTime();
  timer = setInterval(updateTime, 1000);
});

onUnmounted(() => {
  if (timer) clearInterval(timer);
});
</script>

<style lang="scss" scoped>
.dashboard-container {
  width: 100%;
  height: 100%;
  background: no-repeat url(@/assets/images/dashboard.png);
  background-size: cover;
  background-position: center;
  display: flex;
  justify-content: center;
  align-items: center;
}

.flip-clock {
  display: flex;
  align-items: center;
  gap: 8px;
  font-family: "Courier New", monospace;
  color: white;
  text-shadow: 0 2px 6px rgba(0, 0, 0, 0.5);
}

.flip-item {
  width: 60px;
  height: 80px;
  perspective: 300px;
}

.flip-digit {
  width: 100%;
  height: 100%;
  background: rgba(0, 0, 0, 0.7);
  border-radius: 8px;
  display: flex;
  justify-content: center;
  align-items: center;
  font-size: 48px;
  font-weight: bold;
  transform-style: preserve-3d;
  transition: transform 0.5s ease-in-out;
  backface-visibility: hidden;
}

.colon {
  font-size: 48px;
  font-weight: bold;
}
</style>
