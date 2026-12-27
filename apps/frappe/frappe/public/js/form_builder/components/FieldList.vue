<template>
  <div class="field-list">
    <input
      type="text"
      v-model="searchQuery"
      class="form-control field-search"
      :placeholder="__('Search fieldtypes...')"
    />
    <draggable
      :list="filteredFields"
      :clone="clone"
      :sort="false"
      :group="{ name: 'fields', pull: 'clone', put: false }"
      item-key="value"
      tag="ul"
      class="field-type-list"
      @change="onDragChange"
    >
      <template #item="{ element }">
        <li class="field-type-item">{{ element.label }}</li>
      </template>
    </draggable>
  </div>
</template>

<script setup>
import draggable from "vuedraggable";
import { ref, computed } from "vue";
import { useStore } from "../store";
import { clone_field } from "../utils";

const props = defineProps({
  field: Object,
  column: Object,
});

const store = useStore();
const show = ref(true);
const searchQuery = ref("");

const fields = computed(() =>
  frappe.model.all_fieldtypes
    .filter(df => !in_list(frappe.model.layout_fields, df))
    .map(df => ({
      label: __(df),
      value: df,
    }))
);

const filteredFields = computed(() => {
  if (!searchQuery.value) return fields.value;
  return fields.value.filter(f =>
    f.label.toLowerCase().includes(searchQuery.value.toLowerCase())
  );
});

function clone(field) {
  const new_field = {
    df: store.get_df(field.value),
    table_columns: [],
  };
  return clone_field(new_field);
}

function add_new_field(field) {
  const fieldtype = field?.value;
  if (!fieldtype) return;

  let new_field = {
    df: store.get_df(fieldtype),
    table_columns: [],
  };

  let cloned_field = clone_field(new_field);

  let index = 0;
  if (props.field) {
    index = props.column.fields.indexOf(props.field);
  }
  props.column.fields.splice(index + 1, 0, cloned_field);
  store.form.selected_field = cloned_field.df;
  show.value = false;
}

function onDragChange(evt) {
  if (evt.added) {
    add_new_field(evt.added.element);
  }
}
</script>




<style scoped>
.field-list {
	padding: 0;
}

.field-search {
	margin: 8px 0;
	padding: 6px 10px;
	border-radius: 4px;
	width: 100%;
	font-size: 14px;
}

.field-type-list {
	list-style: none;
	margin: 0;
	padding: 0;
	max-height: 400px;
	overflow-y: auto;
}

.field-type-item {
	padding: 8px 10px;
	cursor: pointer;
	border-radius: 4px;
	transition: background 0.2s;

	&:hover {
		background: #f0f0f0;
	}
}
</style>








