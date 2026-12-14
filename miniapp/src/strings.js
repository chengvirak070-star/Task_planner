// Every user-facing string lives here, so Khmer can be added later.

export const strings = Object.freeze({
  appTitle: 'My tasks',
  loading: 'Loading…',
  openInTelegram: 'Open this planner from the Telegram bot.',
  errorGeneric: 'Something went wrong. Please try again.',
  errorOffline: 'No connection. Check your internet and try again.',
  errorSignIn: 'Could not sign you in. Close the planner and open it again from the bot.',
  retry: 'Try again',
  dismiss: 'Dismiss',
  back: 'Back',

  // Home
  tabs: { today: 'Today', upcoming: 'Upcoming', done: 'Done' },
  searchPlaceholder: 'Search tasks',
  addTask: '+ Add task',
  empty: {
    today: 'Nothing due today.',
    upcoming: 'No upcoming tasks.',
    done: 'No finished tasks yet.',
    search: 'No tasks match your search.',
  },
  noSubject: 'No subject',
  noDueDate: 'No due date',
  overdue: 'Overdue',
  stepsProgress: (done, total) => `${done} of ${total} steps`,

  // Done
  todayProgress: "Today's progress",
  doneOfTotal: (done, total) => `${done} of ${total} tasks done`,
  doneAt: (when) => `Done ${when}`,

  // Dates
  today: 'Today',
  tomorrow: 'Tomorrow',
  yesterday: 'Yesterday',

  // Task form
  newTask: 'New task',
  editTask: 'Edit task',
  title: 'Title',
  titlePlaceholder: 'e.g. Database assignment 2',
  titleRequired: 'Please enter a title.',
  subject: 'Subject',
  edit: 'Edit',
  newSubject: '+ New',
  dueDate: 'Due date',
  dueTime: 'Time',
  clearDate: 'Clear',
  priority: 'Priority',
  priorities: { low: 'Low', medium: 'Medium', high: 'High' },
  steps: 'Steps',
  stepsOptional: 'Steps (optional)',
  stepPlaceholder: 'Add a step',
  addStep: 'Add',
  removeStep: (text) => `Remove step: ${text}`,
  reminder: 'Reminder',
  reminderBefore: 'Remind me',
  reminderOptions: [
    { minutes: 15, label: '15 minutes before' },
    { minutes: 30, label: '30 minutes before' },
    { minutes: 60, label: '1 hour before' },
    { minutes: 120, label: '2 hours before' },
    { minutes: 1440, label: '1 day before' },
  ],
  reminderOff: 'Off',
  reminderLabel: (minutes) => {
    if (minutes % 1440 === 0) return minutes === 1440 ? '1 day before' : `${minutes / 1440} days before`;
    if (minutes % 60 === 0) return minutes === 60 ? '1 hour before' : `${minutes / 60} hours before`;
    return `${minutes} minutes before`;
  },
  note: 'Note',
  notePlaceholder: 'Anything to remember',
  save: 'Save',

  // Task detail
  details: 'Details',
  due: 'Due',
  markDone: 'Mark as done',
  markNotDone: 'Mark as not done',
  deleteTask: 'Delete task',
  confirmDeleteTitle: 'Delete this task?',
  confirmDeleteBody: (title) => `"${title}" and its steps will be deleted. This can't be undone.`,
  cancel: 'Cancel',
  delete: 'Delete',
  taskNotFound: 'This task no longer exists.',

  // Subjects sheet
  subjects: 'Subjects',
  subjectPlaceholder: 'New subject name',
  add: 'Add',
  done: 'Done',
  noSubjectsYet: 'No subjects yet. Add your first one below.',
  deleteSubject: (name) => `Delete subject ${name}`,
  subjectExists: 'You already have a subject with that name.',

  // Imports from the bot (FR-12 Edit)
  importIntro: 'Check what I read from your message, then tap Save.',
  importUnreadable: "Couldn't read this. Please type the task.",
  importTurnedIn: 'It says "Turned in", so it will be saved as done.',
  importHandled: 'This card was already saved or cancelled in the chat.',
  importMissing: 'This import no longer exists.',
  checkThis: "Please check this: I wasn't sure.",
  goToTasks: 'Go to my tasks',
});
