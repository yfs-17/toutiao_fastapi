<template>
  <div class="session-panel">
    <div class="session-header">
      <span>对话记录</span>
      <slot name="close"></slot>
    </div>

    <van-button
      block
      type="primary"
      icon="plus"
      size="small"
      :disabled="streaming"
      @click="$emit('new')"
    >
      新建对话
    </van-button>

    <div class="session-list">
      <div
        v-for="item in conversations"
        :key="item.id"
        :class="['session-item', { active: item.id === currentId }]"
        @click="$emit('select', item.id)"
      >
        <span class="session-title">{{ item.title }}</span>
        <van-icon
          name="delete-o"
          class="session-del"
          @click.stop="$emit('delete', item)"
        />
      </div>
      <van-empty v-if="!conversations.length" description="还没有对话" />
    </div>
  </div>
</template>

<script setup>
defineProps({
  conversations: {
    type: Array,
    default: () => [],
  },
  currentId: {
    type: [Number, String],
    default: null,
  },
  streaming: {
    type: Boolean,
    default: false,
  },
});

defineEmits(['new', 'select', 'delete']);
</script>

<style scoped>
.session-panel {
  height: 100%;
  display: flex;
  flex-direction: column;
  padding: 12px;
  box-sizing: border-box;
}

.session-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 16px;
  font-weight: 600;
  margin-bottom: 12px;
}

.session-list {
  flex: 1;
  overflow-y: auto;
  margin-top: 10px;
}

.session-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 11px 10px;
  border-radius: 8px;
  font-size: 14px;
  color: #323233;
  margin-bottom: 4px;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.session-item:hover {
  background-color: #f2f3f5;
}

.session-item.active {
  background-color: #e8f3ff;
  color: #1989fa;
}

.session-title {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  margin-right: 8px;
}

.session-del {
  color: #c8c9cc;
  padding: 4px;
}
</style>
