export interface NotificationLike {
  id: number;
  is_read?: boolean;
}

/** Marks observed notification IDs and returns unread IDs seen for the first time. */
export function trackNotificationBatch<T extends NotificationLike>(
  notifications: T[],
  seenIds: Set<number>,
  suppressNewItems: boolean,
): T[] {
  const unseen = suppressNewItems
    ? []
    : notifications.filter((notification) => !notification.is_read && !seenIds.has(notification.id));
  notifications.forEach((notification) => seenIds.add(notification.id));
  return unseen;
}
