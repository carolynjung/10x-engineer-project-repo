"""FastAPI routes for PromptLab"""
from datetime import datetime
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import Optional

from app.models import (
    Prompt, PromptCreate, PromptUpdate,
    Collection, CollectionCreate,
    PromptList, CollectionList, HealthResponse,
    get_current_time, PromptPatch,
    PromptVersion, PromptVersionList 
)
from app.storage import storage
from app.utils import sort_prompts_by_date, filter_prompts_by_collection, search_prompts
from app import __version__

""" Sets up basic FastAPI application metadata """
app = FastAPI(
    title="PromptLab API",
    description="AI Prompt Engineering Platform",
    version=__version__
)

# CORS middleware
""" This enables CORS for the application, allowing any origin to make requests and 
 including any HTTP methods and headers, along with supporting credentials
"""
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============== Helpers ==============

def _save_version(prompt: Prompt, created_at: datetime) -> PromptVersion:
    """
    Save a snapshot of the prompt as version number prompt.current_version.

    The caller sets current_version before calling. The snapshot copies the
    prompt's title, content and description; change_note is left as None.

    Args:
        prompt: The prompt to snapshot, with current_version already set.
        created_at: When the version was made: the prompt's created_at for
            version 1, or its updated_at for later versions.

    Returns:
        The saved PromptVersion.
    """
    return storage.add_version(PromptVersion(
        prompt_id=prompt.id,
        version_number=prompt.current_version,
        title=prompt.title,
        content=prompt.content,
        description=prompt.description,
        created_at=created_at
    ))

# ============== Health Check ==============

@app.get("/health", response_model=HealthResponse)
def health_check():
    """
    Return the API status (“healthy”) and current version.

    This endpoint checks the status of the application and returns its current version.

    Returns:
        HealthResponse: An object containing the status and version of the API.
    """
    return HealthResponse(status="healthy", version=__version__)


# ============== Prompt Endpoints ==============

@app.get("/prompts", response_model=PromptList)
def list_prompts(
    collection_id: Optional[str] = None,
    search: Optional[str] = None
):
    """
    Return prompts newest first, optionally filtered by collection_id and search.

    This endpoint retrieves prompts, filters them by the specified collection ID,
    or searches based on a query. The results are sorted in descending order
    by creation date (newest first).

    Args:
        collection_id: An optional collection ID to filter prompts.
        search: An optional search string to filter prompts.

    Returns:
        A PromptList object containing the filtered and sorted prompts.
    """
    prompts = storage.get_all_prompts()
    
    # Filter by collection if specified
    if collection_id:
        prompts = filter_prompts_by_collection(prompts, collection_id)
    
    # Search if query provided
    if search:
        prompts = search_prompts(prompts, search)
    
    # Sort by date (newest first)
    # Note: There might be an issue with the sorting...
    prompts = sort_prompts_by_date(prompts, descending=True)
    
    return PromptList(prompts=prompts, total=len(prompts))


@app.get("/prompts/{prompt_id}", response_model=Prompt)
def get_prompt(prompt_id: str):
    """
    Return the prompt with this ID, or raise 404 if it does not exist.

    Args:
        prompt_id: The unique identifier of the prompt to retrieve.

    Returns:
        The Prompt object if found.

    Raises:
        HTTPException: If the prompt with the given ID does not exist (404 Not Found).
    """
    prompt = storage.get_prompt(prompt_id)
    # Check if prompt is not found
    # None leads to a TypeError
    if prompt is None:
        raise HTTPException(status_code=404, detail="Prompt not found")

    # Only if found
    return prompt


@app.post("/prompts", response_model=Prompt, status_code=201)
def create_prompt(prompt_data: PromptCreate):
    """
    Create a prompt and return it with its generated ID and timestamps.

    This function validates the existence of the collection if a collection ID is provided
    and creates a new prompt in storage using the provided data.

    Args:
        prompt_data (PromptCreate): Data for creating the prompt, including optional collection ID.

    Returns:
        Prompt: The created Prompt object.

    Raises:
        HTTPException: If the provided collection ID does not correspond to an existing collection (400 Bad Request).
    """

    # Validate collection exists if provided
    if prompt_data.collection_id:
        collection = storage.get_collection(prompt_data.collection_id)
        if collection is None:
            raise HTTPException(status_code=400, detail="Collection not found")
    
    prompt = Prompt(**prompt_data.model_dump())
    storage.create_prompt(prompt)

    # Version 1 is a snapshot of the new prompt, saved at the prompt's created_at
    _save_version(prompt, prompt.created_at)
    return prompt


@app.put("/prompts/{prompt_id}", response_model=Prompt)
def update_prompt(prompt_id: str, prompt_data: PromptUpdate):
    """Replace all editable fields of a prompt (PUT).

    title and content are required. description and collection_id are set to
    the values sent, or None if omitted. id and created_at are kept, and
    updated_at is set to the current time. If title, content or description
    changed, a new version is saved and current_version goes up by 1;
    otherwise current_version is kept.

    Args:
        prompt_id: The unique identifier of the prompt to replace.
        prompt_data (PromptUpdate): The full set of new field values.

    Returns:
        The updated Prompt object.

    Raises:
        HTTPException: If the prompt with the given ID does not exist (404 Not Found).
        HTTPException: If the prompt is associated with a non-existent collection (400 Bad Request).
    """
    existing = storage.get_prompt(prompt_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Prompt not found")
    
    # Validate collection if provided
    if prompt_data.collection_id:
        collection = storage.get_collection(prompt_data.collection_id)
        if collection is None:
            raise HTTPException(status_code=400, detail="Collection not found")
    
    # A new version is needed only if title, content or description changed
    changed = (
        (prompt_data.title, prompt_data.content, prompt_data.description)
        != (existing.title, existing.content, existing.description)
    )
    current_version = existing.current_version + 1 if changed else existing.current_version

    # Update the prompt; set updated_at to the current time and keep current_version
    updated_prompt = Prompt(
        id=existing.id,
        title=prompt_data.title,
        content=prompt_data.content,
        description=prompt_data.description,
        collection_id=prompt_data.collection_id,
        created_at=existing.created_at,
        updated_at=get_current_time(),
        current_version=current_version
    )

    if changed:
        # The new version is saved at the time of the change
        _save_version(updated_prompt, updated_prompt.updated_at)

    return storage.update_prompt(prompt_id, updated_prompt)

@app.patch("/prompts/{prompt_id}", response_model=Prompt)
def partial_update_prompt(prompt_id: str, prompt_data: PromptPatch):
    """
    Update only the fields sent (PATCH) and return the updated prompt.

    This endpoint allows updating only the fields that are provided in the request body.
    The updated_at timestamp is always set to the current time on successful updates.
    If title, content or description changed, a new version is saved and
    current_version goes up by 1; otherwise current_version is kept.

    Args:
        prompt_id: The unique identifier of the prompt to update.
        prompt_data: An object containing the fields to update in the prompt.

    Returns:
        The updated Prompt object with a new updated_at.

    Raises:
        HTTPException: If the prompt with the given ID does not exist (404 Not Found).
        HTTPException: If collection_id is provided and the collection does not exist (400 Bad Request).
        HTTPException: If title or content is sent as null (422 Unprocessable Entity).
    """
    
    existing = storage.get_prompt(prompt_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Prompt not found")

    # Only the fields the client actually sent
    # model_dump turns request into a dict, excluding unset fields (fields not sent by the client)
    updates = prompt_data.model_dump(exclude_unset=True)

    # title and content are required on a prompt, so they cannot be cleared
    for field in ("title", "content"):
        if field in updates and updates[field] is None:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")

    collection_id = updates.get("collection_id")
    if collection_id and storage.get_collection(collection_id) is None:
        raise HTTPException(status_code=400, detail="Collection not found")

    # Update the updated_at timestamp
    updated = existing.model_copy(update={**updates, "updated_at": get_current_time()})

    # A new version is needed only if title, content or description changed
    changed = (
        (updated.title, updated.content, updated.description)
        != (existing.title, existing.content, existing.description)
    )
    if changed:
        updated = updated.model_copy(update={"current_version": existing.current_version + 1})
        # The new version is saved at the time of the change
        _save_version(updated, updated.updated_at)

    # Save the updated prompt to storage
    return storage.update_prompt(prompt_id, updated)

@app.delete("/prompts/{prompt_id}", status_code=204)
def delete_prompt(prompt_id: str):
    """
    Delete the prompt with this ID, or raise 404 if it does not exist.

    This endpoint attempts to remove a prompt from the storage. If the prompt does not exist,
    a 404 HTTPException is raised.

    Args:
        prompt_id: The unique identifier of the prompt to delete.

    Returns:
        None: Indicates successful deletion of the prompt.

    Raises:
        HTTPException: If the prompt with the given ID does not exist (404 Not Found).
    """
    if not storage.delete_prompt(prompt_id):
        raise HTTPException(status_code=404, detail="Prompt not found")
    return None

# ============== Prompt Version Endpoints ==============

@app.get("/prompts/{prompt_id}/versions", response_model=PromptVersionList)
def list_prompt_versions(prompt_id: str):
    """
    Return every saved version of a prompt, newest first, and how many there are.

    Every prompt has at least version 1, so the list is never empty.

    Args:
        prompt_id: The unique identifier of the prompt whose versions to list.

    Returns:
        A PromptVersionList with the prompt's versions and their total.

    Raises:
        HTTPException: If the prompt with the given ID does not exist (404 Not Found).
    """
    prompt = storage.get_prompt(prompt_id)
    if prompt is None:
        raise HTTPException(status_code=404, detail="Prompt not found")

    # Newest first: highest version_number at the top
    versions = sorted(storage.get_versions(prompt_id), key=lambda v: v.version_number, reverse=True)
    return PromptVersionList(versions=versions, total=len(versions))

# ============== Collection Endpoints ==============

@app.get("/collections", response_model=CollectionList)
def list_collections():
    """
    Return all collections and their total count.

    This endpoint returns a CollectionList object containing all collections and
    the total number of collections available.

    Returns:
        CollectionList: An object containing a list of collections and the total
        count of collections.
    """
    collections = storage.get_all_collections()
    return CollectionList(collections=collections, total=len(collections))


@app.get("/collections/{collection_id}", response_model=Collection)
def get_collection(collection_id: str):
    """
    Return the collection with this ID, or raise 404 if it does not exist.

    This function fetches a collection from the storage and raises a 404 HTTPException if not found.

    Args:
        collection_id (str): The unique identifier of the collection to retrieve.

    Returns:
        Collection: The requested collection object if found.

    Raises:
        HTTPException: If the collection with the given ID does not exist (404 Not Found).
    """
    collection = storage.get_collection(collection_id)
    if collection is None:
        raise HTTPException(status_code=404, detail="Collection not found")
    return collection


@app.post("/collections", response_model=Collection, status_code=201)
def create_collection(collection_data: CollectionCreate):
    """
    Create a collection and return it with its generated ID and creation time.

    This function accepts collection creation data, validates it, and creates
    a new collection in the storage system.

    Args:
        collection_data (CollectionCreate): The data for the collection to be created.

    Returns:
        Collection: The created Collection object.
    """
    collection = Collection(**collection_data.model_dump())
    return storage.create_collection(collection)


@app.delete("/collections/{collection_id}", status_code=204)
def delete_collection(collection_id: str):
    """
    Delete a collection and its associated prompts by its unique identifier.

    This endpoint removes a collection from storage and also deletes any
    associated prompts to maintain data integrity.

    Args:
        collection_id: The unique identifier of the collection to delete.

    Returns:
        None

    Raises:
        HTTPException: If the collection with the given ID does not exist (404 Not Found).
    """
    if not storage.delete_collection(collection_id):
        raise HTTPException(status_code=404, detail="Collection not found")
    
    # Delete all of the prompts associated with the deleted collection
    prompts_to_delete = storage.get_prompts_by_collection(collection_id)
    for prompt in prompts_to_delete:
        storage.delete_prompt(prompt.id)
    
    return None

