<script setup>
defineProps({ height: { type: Number, default: 28 } })
// Official full logo from Spotify's newsroom brand assets (required attribution for Spotify content).
const SRC = 'https://storage.googleapis.com/pr-newsroom-wp/1/2023/05/Spotify_Full_Logo_RGB_White.png'
</script>

<template>
  <img :src="SRC" alt="Spotify" :style="{ height: `${height}px`, width: 'auto', display: 'block' }" referrerpolicy="no-referrer" />
</template>
