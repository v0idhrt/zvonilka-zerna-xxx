// Exercise the visible popover and its accessible names, including in dialogs.
export async function choose(trigger, choice) {
  const list = trigger.page().getByRole("listbox");
  await trigger.click();
  const option =
    typeof choice === "number"
      ? list.getByRole("option").nth(choice)
      : list.getByRole("option", { name: choice, exact: true });
  await option.click();
  await list.waitFor({ state: "hidden" });
}
