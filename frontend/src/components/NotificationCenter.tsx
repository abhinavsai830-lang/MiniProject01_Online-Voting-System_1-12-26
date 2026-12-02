import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell, Check } from 'lucide-react'
import { getApiErrorMessage, getMyNotifications, markNotificationRead } from '../services/api'
import { supabase } from '../services/auth'

const pageSize = 10

function NotificationCenter({
  recipientId,
  accessToken,
}: {
  recipientId: string
  accessToken: string
}) {
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [offset, setOffset] = useState(0)
  const [realtimeStatus, setRealtimeStatus] = useState<
    'connecting' | 'connected' | 'unavailable'
  >('connecting')
  const notificationsQuery = useQuery({
    queryKey: ['my-notifications', offset],
    queryFn: () => getMyNotifications(pageSize, offset),
    enabled: open,
    refetchInterval:
      open && (!supabase || realtimeStatus !== 'connected') ? 30_000 : false,
  })
  useEffect(() => {
    if (!open) return
    const client = supabase
    if (!client) return

    let active = true
    void client.realtime.setAuth(accessToken)
    const channel = client
      .channel(`user-notifications:${recipientId}`)
      .on(
        'postgres_changes',
        {
          event: 'INSERT',
          schema: 'public',
          table: 'notifications',
          filter: `recipient_id=eq.${recipientId}`,
        },
        () => {
          void queryClient.invalidateQueries({ queryKey: ['my-notifications'] })
        },
      )
      .subscribe((status) => {
        if (!active) return
        if (status === 'SUBSCRIBED') setRealtimeStatus('connected')
        if (status === 'CHANNEL_ERROR' || status === 'TIMED_OUT' || status === 'CLOSED') {
          setRealtimeStatus('unavailable')
        }
      })

    return () => {
      active = false
      void client.removeChannel(channel)
    }
  }, [accessToken, open, queryClient, recipientId])
  const markReadMutation = useMutation({
    mutationFn: markNotificationRead,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['my-notifications'] }),
  })

  return (
    <div className="notification-center">
      <button
        className="quiet-button notification-toggle"
        type="button"
        aria-expanded={open}
        aria-controls="notification-panel"
        onClick={() => {
          if (!open) setRealtimeStatus('connecting')
          setOpen(!open)
        }}
      >
        <Bell size={15} /> Notifications
        {Boolean(notificationsQuery.data?.unread_count) && (
          <span className="notification-count">{notificationsQuery.data?.unread_count}</span>
        )}
      </button>
      {open && (
        <section className="notification-panel" id="notification-panel" aria-label="Notifications">
          <div className="notification-panel-heading">
            <strong>Notifications</strong>
            <span>{notificationsQuery.data?.unread_count ?? 0} unread</span>
          </div>
          {(!supabase || realtimeStatus === 'unavailable') && (
            <p className="status-help" role="status">
              Live updates are unavailable; checking for new notifications periodically.
            </p>
          )}
          {notificationsQuery.isPending ? (
            <p className="workspace-loading" role="status">Loading notifications…</p>
          ) : notificationsQuery.isError ? (
            <p className="form-error" role="alert">{getApiErrorMessage(notificationsQuery.error)}</p>
          ) : notificationsQuery.data.items.length === 0 ? (
            <p className="empty-copy">You have no notifications.</p>
          ) : (
            <div className="notification-list">
              {notificationsQuery.data.items.map((notification) => (
                <article
                  className={notification.read_at ? 'notification-item' : 'notification-item notification-unread'}
                  key={notification.id}
                >
                  <strong>{notification.title}</strong>
                  <p>{notification.body}</p>
                  <time dateTime={notification.created_at}>
                    {new Intl.DateTimeFormat(undefined, {
                      dateStyle: 'medium',
                      timeStyle: 'short',
                    }).format(new Date(notification.created_at))}
                  </time>
                  {!notification.read_at && (
                    <button
                      className="quiet-button"
                      type="button"
                      disabled={markReadMutation.isPending}
                      onClick={() => markReadMutation.mutate(notification.id)}
                    >
                      <Check size={14} /> Mark read
                    </button>
                  )}
                </article>
              ))}
            </div>
          )}
          {markReadMutation.isError && (
            <p className="form-error" role="alert">{getApiErrorMessage(markReadMutation.error)}</p>
          )}
          {notificationsQuery.data && (
            <div className="notification-pagination">
              <button
                className="button button-secondary"
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - pageSize))}
              >
                Previous
              </button>
              <button
                className="button button-secondary"
                type="button"
                disabled={!notificationsQuery.data.has_more}
                onClick={() => setOffset(offset + pageSize)}
              >
                Older
              </button>
            </div>
          )}
        </section>
      )}
    </div>
  )
}

export default NotificationCenter
