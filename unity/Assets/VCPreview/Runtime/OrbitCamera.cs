using UnityEngine;

namespace VCPreview
{
    /// <summary>Preview camera: right mouse drag orbits, middle mouse drag pans, the wheel zooms, F frames the
    /// character. With "follow" it keeps the character in the middle as it walks around.</summary>
    public class OrbitCamera : MonoBehaviour
    {
        public Transform target;
        public bool follow;
        public Vector3 pivot = new Vector3(0f, 1.1f, 0f);
        public float distance = 3.2f, yaw = 180f, pitch = 8f;

        Vector3 followOffset;

        void LateUpdate()
        {
            if (Input.GetMouseButton(1))
            {
                yaw += Input.GetAxis("Mouse X") * 4f;
                pitch = Mathf.Clamp(pitch - Input.GetAxis("Mouse Y") * 4f, -80f, 85f);
            }
            if (Input.GetMouseButton(2))
            {
                float k = distance * 0.02f;
                pivot -= transform.right * Input.GetAxis("Mouse X") * k + transform.up * Input.GetAxis("Mouse Y") * k;
            }
            float wheel = Input.GetAxis("Mouse ScrollWheel");
            if (Mathf.Abs(wheel) > 1e-4f)
                distance = Mathf.Clamp(distance * (1f - wheel * 1.5f), 0.3f, 30f);
            if (Input.GetKeyDown(KeyCode.F) && target != null)
                Frame();
            Vector3 p = pivot;
            if (follow && target != null)
                p = target.position + followOffset;
            Apply(p);
        }

        public void Frame()
        {
            if (target == null)
                return;
            followOffset = new Vector3(0f, 1.1f, 0f);
            pivot = target.position + followOffset;
            distance = 3.2f;
        }

        public void SetFollow(bool on)
        {
            if (on && target != null)
                followOffset = pivot - target.position;
            else if (!on && target != null && follow)
                pivot = target.position + followOffset;
            follow = on;
        }

        public void Apply(Vector3 p)
        {
            Quaternion r = Quaternion.Euler(pitch, yaw, 0f);
            transform.position = p - r * Vector3.forward * distance;
            transform.rotation = r;
        }
    }
}
