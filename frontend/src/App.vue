<template>
  <div id="app">
    <el-container class="layout-container">
      <el-header class="header">
        <h1>Tesla DashCam Viewer</h1>
      </el-header>
      <el-main class="main-content">
        <router-view />
      </el-main>
    </el-container>
  </div>
</template>

<script setup lang="ts">
// App逻辑
</script>

<style scoped>
.layout-container {
  height: 100vh;
}

.header {
  background-color: #2c3e50;
  color: white;
  display: flex;
  align-items: center;
  padding: 0 20px;
}

.header h1 {
  margin: 0;
  font-size: 24px;
}

.main-content {
  padding: 0;
  height: calc(100vh - 60px);
}
</style>