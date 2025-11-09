<template>
  <div id="app">
    <v-app>
      <v-container>
        <router-view />
      </v-container>
    </v-app>
  </div>
</template>

<script>
export default {
  name: 'App',
  data() {
    return {
      tab: 0,
    };
  },
};
</script>

<style>
/* 必要に応じてスタイルを追加 */
</style>